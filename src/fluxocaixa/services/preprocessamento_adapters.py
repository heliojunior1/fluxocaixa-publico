"""Adapters de pré-processamento por tipo de importação (spec importacao-arquivos).

Cada adapter valida (dry-run, sem gravar) produzindo um Preview e sabe gravar
as linhas aprovadas reusando os serviços de gravação — assim preview e
gravação nunca divergem.
"""
import csv
import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation
from io import StringIO

from ..models import DomicilioBancario, FundoInvestimento, PosicaoFundo
from .preprocessamento import LinhaPreview, Preview, registrar_adapter
from .validacao import RegraNegocioError
from ..utils import relogio


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", (s or "")).encode("ascii", "ignore").decode()
    return s.strip().lower()


def _ler_csv(content: bytes) -> tuple:
    texto = content.decode("utf-8-sig")
    primeira = texto.splitlines()[0] if texto.strip() else ""
    sep = ";" if ";" in primeira else ","
    reader = csv.reader(StringIO(texto), delimiter=sep)
    linhas = [row for row in reader if any(c.strip() for c in row)]
    if not linhas:
        return [], []
    return linhas[0], linhas[1:]


def _dec(v) -> Decimal:
    return Decimal(str(v).replace(".", "").replace(",", ".") if (isinstance(v, str) and "," in v)
                   else str(v))




class _AdapterSaldos:
    """Saldos pela tela (importacao-arquivos R16): VÁRIOS arquivos do modelo;
    o arquivo com erro de estrutura é recusado sozinho, com o motivo; cada
    linha leva o arquivo e a linha do arquivo; o resumo por arquivo viaja no
    contexto (`arquivos` — `resumo` é dos lançamentos)."""

    tipo = "saldos"

    def parse_validar(self, content: bytes, filename: str, contexto: dict | None = None) -> Preview:
        return self.parse_validar_varios([(filename, content, None)], contexto)

    def parse_validar_varios(self, arquivos, contexto: dict | None = None) -> Preview:
        """`arquivos`: `[(nome, conteúdo | None, motivo de recusa | None)]`."""
        from ..models.base import db as _db
        from .importacao_saldo_arquivos import ler_arquivo
        from .validacao import RegraNegocioError

        contas = {(c.cod_banco, c.num_agencia, c.num_conta): c for c in DomicilioBancario.query.all()}
        fundos = {f.cod_fundo: f for f in FundoInvestimento.query.all()}
        # UMA query para as chaves ativas (importacao-arquivos R7 — achado P5)
        chaves_ativas = {
            (sc, sf, dt) for (sc, sf, dt) in _db.session.query(
                PosicaoFundo.seq_conta, PosicaoFundo.seq_fundo,
                PosicaoFundo.dat_saldo).filter_by(ind_status='A').all()
        }
        escolha = (contexto or {}).get("layout") or "auto"
        from .importacao_saldo_layout import carregar_layouts

        carregadas = carregar_layouts()  # uma vez por envio (antes: N×M consultas)
        resumo, linhas, numero = [], [], 0
        for indice, (nome, conteudo, motivo) in enumerate(arquivos):
            item = {"indice": indice, "nome": nome, "formato": None, "situacao": "RECUSADO",
                    "motivo": motivo, "validas": 0, "com_erro": 0, "soma": "0.00",
                    "puladas": 0, "avisos": [], "seq_fonte": None, "sigla": None,
                    "data_referencia": None, "dias": []}
            resumo.append(item)
            if motivo is not None:
                continue
            fonte, erro_modelo = None, None
            if escolha in ("auto", "modelo"):
                try:
                    layout, dados = ler_arquivo(conteudo)
                except RegraNegocioError as exc:
                    erro_modelo = exc.mensagem
            if escolha.startswith("fonte:") or (escolha == "auto" and erro_modelo):
                # importacao-arquivos R17: layout cadastrado (escolhido ou detectado)
                fonte, item["motivo"] = self._fonte_do_arquivo(escolha, conteudo, erro_modelo,
                                                               carregadas)
                if fonte is None:
                    continue
                numero = self._ler_por_layout(item, nome, conteudo, fonte, numero, linhas,
                                              contas, fundos, chaves_ativas)
                continue
            if erro_modelo:
                item["motivo"] = erro_modelo
                continue
            item.update(formato="TRANSICAO" if layout == "transicao" else "MODELO",
                        situacao="ACEITO")
            soma = Decimal(0)
            for linha_arquivo, campos in dados:
                numero += 1
                lp = self._validar_linha(numero, layout, campos, contas, fundos, chaves_ativas)
                lp.dados.setdefault("_exibe", {}).update({"Arquivo": nome, "Linha": linha_arquivo})
                lp.dados["_arquivo"] = indice
                linhas.append(lp)
                if lp.status == "erro":
                    item["com_erro"] += 1
                else:
                    item["validas"] += 1
                    soma += Decimal(lp.dados["val_saldo"])
            item["soma"] = str(soma.quantize(Decimal("0.01")))
            item["dias"] = sorted({l.dados["dat_saldo"] for l in linhas
                                   if l.dados.get("_arquivo") == indice and "dat_saldo" in l.dados})
        linhas = self._um_por_dia(resumo, linhas)
        if contexto is not None:
            contexto["arquivos"] = resumo
        nome_exibido = arquivos[0][0] if len(arquivos) == 1 else f"{len(arquivos)} arquivos"
        colunas = ["Arquivo", "Linha", "Data", "Conta", "Fundo", "Aplicações", "Resgates", "Saldo"]
        return Preview(tipo=self.tipo, arquivo=nome_exibido, colunas=colunas, linhas=linhas,
                       contexto=contexto or {})

    @staticmethod
    def _fonte_do_arquivo(escolha, conteudo, erro_modelo, carregadas):
        """`(fonte, motivo de recusa)` — escolhida ou detectada pelo cabeçalho."""
        from .importacao_saldo_layout import detectar

        if escolha.startswith("fonte:"):
            seq = escolha.partition(":")[2]
            fonte = next((f for f, _ in carregadas if str(f.seq_fonte_extracao) == seq), None)
            return (fonte, None) if fonte else (None, "O layout escolhido não está disponível.")
        candidatas = detectar(conteudo, carregadas)
        if not candidatas:
            return None, erro_modelo  # o motivo do modelo, como a referência
        if len(candidatas) > 1:
            nomes = ", ".join(f.nom_fonte for f in candidatas)
            return None, f"O arquivo corresponde a mais de um layout cadastrado ({nomes}): escolha o layout."
        return candidatas[0], None

    def _ler_por_layout(self, item, nome, conteudo, fonte, numero, linhas, contas, fundos, chaves):
        from .importacao_saldo_layout import fonte_do_layout, ler_por_layout
        from .validacao import RegraNegocioError

        _, sigla = fonte_do_layout(fonte.seq_fonte_extracao)
        if sigla is None:
            item["motivo"] = "O layout escolhido não está disponível."
            return numero
        try:
            extraidas, avisos, data_ref = ler_por_layout(nome, conteudo, fonte)
        except RegraNegocioError as exc:
            item["motivo"] = exc.mensagem
            return numero
        item.update(formato=fonte.nom_fonte, situacao="ACEITO", seq_fonte=fonte.seq_fonte_extracao,
                    sigla=sigla, puladas=len(avisos),
                    avisos=[a.mensagem[:160] for a in avisos[:5]],
                    data_referencia=data_ref.isoformat() if data_ref else None)
        soma = Decimal(0)
        # na ordem das linhas do arquivo, com a linha FÍSICA (a da LinhaExtraida
        # vem do motor; a do ErroLinha, idem)
        def _fisica(x):
            return getattr(x, "numero_linha", None) or getattr(x, "numero", 0) or 0

        for extraida in sorted(extraidas, key=_fisica):
            numero += 1
            lp = self._validar_extraida(numero, extraida, contas, fundos, chaves)
            lp.dados.setdefault("_exibe", {}).update({"Arquivo": nome, "Linha": _fisica(extraida)})
            lp.dados["_arquivo"] = item["indice"]
            linhas.append(lp)
            if lp.status == "erro":
                item["com_erro"] += 1
            else:
                item["validas"] += 1
                soma += Decimal(lp.dados["val_saldo"])
        item["soma"] = str(soma.quantize(Decimal("0.01")))
        # dias do arquivo (regra "um arquivo por layout e dia"): os da data de
        # referência e os das linhas
        item["dias"] = sorted({l.dados["dat_saldo"] for l in linhas
                               if l.dados.get("_arquivo") == item["indice"] and "dat_saldo" in l.dados}
                              | ({data_ref.isoformat()} if data_ref else set()))
        return numero

    def _validar_extraida(self, n, linha, contas, fundos, chaves) -> LinhaPreview:
        """Linha do motor de layout (já tipada): mesmas regras de cadastro do
        modelo (conta, conta inativa, fundo inativo, tamanhos)."""
        from ..extracao.conector import ErroLinha
        from .importacao_saldo_arquivos import (
            APLICACOES_INVALIDAS,
            CONTA_INCOMPLETA,
            RESGATES_INVALIDOS,
            SALDO_GRANDE,
            cabe_na_coluna,
        )

        if isinstance(linha, ErroLinha):
            return LinhaPreview(n, "erro", linha.mensagem, {})
        if linha.dat_saldo is None:
            return LinhaPreview(n, "erro", "Data não informada.", {})
        banco, ag, num = (str(x or "").strip() for x in (linha.cod_banco, linha.num_agencia, linha.num_conta))
        erros = [] if (banco and ag and num) else [CONTA_INCOMPLETA]
        valores = {"saldo": linha.val_saldo, "aplicacoes": linha.val_aplicacoes,
                   "resgates": linha.val_resgates}
        for chave, mensagem in (("saldo", SALDO_GRANDE), ("aplicacoes", APLICACOES_INVALIDAS),
                                ("resgates", RESGATES_INVALIDOS)):
            valor = valores[chave]
            if valor is not None and not isinstance(valor, Decimal):
                erros.append(mensagem if chave != "saldo" else
                             f"Saldo: o valor \"{valor}\" não é um número (use a transformação 'decimal').")
            elif valor is not None and not cabe_na_coluna(valor):
                erros.append(mensagem)
        return self._cadastro(n, linha.dat_saldo, banco, ag, num, (linha.cod_fundo or "").strip(),
                              valores, erros, contas, fundos, chaves, exige_fundo=True,
                              dsc_fundo=(linha.dsc_fundo or "").strip())

    def _validar_linha(self, n, layout, campos, contas, fundos, chaves_ativas) -> LinhaPreview:
        from .importacao_saldo_arquivos import (
            CONTA_INCOMPLETA,
            data_br,
            validar_valores,
        )
        from .validacao import RegraNegocioError

        try:  # data vazia ou inválida encerra a linha sozinha (como a referência)
            dat = data_br(campos.get("data"))
        except RegraNegocioError as exc:
            return LinhaPreview(n, "erro", exc.mensagem, {})
        erros = []
        if layout == "transicao":
            partes = [p.strip() for p in (campos.get("conta") or "").split("/", 2)]
            if len(partes) != 3:  # uma barra só derrubava o envio inteiro (500)
                erros.append("Conta deve ser Banco/Agência/Número")
                banco = ag = num = ""
            else:
                banco, ag, num = partes
            cod_fundo = "GERAL"
        else:
            banco, ag, num = campos.get("banco"), campos.get("agencia"), campos.get("conta")
            cod_fundo = campos.get("codfundo") or ""
            if not (banco and ag and num):
                erros.append(CONTA_INCOMPLETA)
        valores, erros_valor = validar_valores(campos, layout)
        return self._cadastro(n, dat, banco, ag, num, cod_fundo, valores, erros, contas, fundos,
                              chaves_ativas, exige_fundo=layout != "transicao",
                              erros_valor=erros_valor)

    def _cadastro(self, n, dat, banco, ag, num, cod_fundo, valores, erros, contas, fundos,
                  chaves_ativas, exige_fundo, dsc_fundo=None, erros_valor=()) -> LinhaPreview:
        """Regras de cadastro comuns ao modelo e ao layout cadastrado."""
        from .importacao_saldo_arquivos import CODIGO_FUNDO_LONGO, FUNDO_NAO_INFORMADO
        from .validacao import RegraNegocioError

        erros = list(erros)
        # ordem da referência: conta, depois fundo, depois valores
        conta = contas.get((banco, ag, num)) if banco and ag and num else None
        if banco and ag and num and conta is None:
            erros.append(f"Conta {banco}/{ag}/{num} não cadastrada")
        elif conta is not None and not conta.aceita_movimento_em(dat):
            from .conta_bancaria_service import exigir_conta_aceita

            try:  # mesma regra da gravação (cadastros-nucleo R34)
                exigir_conta_aceita(conta, dat)
            except RegraNegocioError as exc:
                erros.append(exc.mensagem)
        if exige_fundo:
            if not cod_fundo:
                erros.append(FUNDO_NAO_INFORMADO)
            elif len(cod_fundo) > 10:
                erros.append(CODIGO_FUNDO_LONGO)
        fundo = fundos.get(cod_fundo)
        if fundo is not None and fundo.ind_status != "A":
            from .saldo_fundo_service import MSG_FUNDO_INATIVO

            erros.append(MSG_FUNDO_INATIVO)
        erros += list(erros_valor)
        if erros:
            return LinhaPreview(n, "erro", "; ".join(erros), {})

        apl, resg, saldo = valores["aplicacoes"], valores["resgates"], valores["saldo"]
        dados = {
            "banco": banco, "agencia": ag, "conta": num, "cod_fundo": cod_fundo,
            "dsc_fundo": (dsc_fundo or f"Fundo {cod_fundo}")[:120],
            "dat_saldo": dat.isoformat(), "val_saldo": str(saldo),
            "val_aplicacoes": None if apl is None else str(apl),
            "val_resgates": None if resg is None else str(resg),
            "_exibe": {"Data": dat.strftime("%d/%m/%Y"), "Conta": f"{banco}/{ag}/{num}",
                       "Fundo": cod_fundo,
                       "Aplicações": "mantém" if apl is None else str(apl),
                       "Resgates": "mantém" if resg is None else str(resg),
                       "Saldo": str(saldo)},
        }
        avisos = []
        if fundo is None and cod_fundo != "GERAL":
            avisos.append(f"fundo '{cod_fundo}' será auto-cadastrado pendente de revisão")
        elif fundo is not None and (conta.seq_conta, fundo.seq_fundo, dat) in chaves_ativas:
            avisos.append("substituirá o saldo ativo existente")
        if avisos:
            return LinhaPreview(n, "aviso", "; ".join(avisos), dados)
        return LinhaPreview(n, "ok", None, dados)

    @staticmethod
    def _um_por_dia(resumo, linhas):
        """Dois arquivos ACEITOS do mesmo layout cadastrado com dia em comum →
        os dois recusados (importacao-arquivos R17, como a referência)."""
        recusados = set()
        aceitos = [a for a in resumo if a["situacao"] == "ACEITO" and a["seq_fonte"]]
        for i, a in enumerate(aceitos):
            for b in aceitos[i + 1:]:
                comuns = sorted(set(a["dias"]) & set(b["dias"]))
                if a["seq_fonte"] == b["seq_fonte"] and comuns:
                    dia = date.fromisoformat(comuns[0]).strftime("%d/%m/%Y")
                    for item in (a, b):
                        recusados.add(item["indice"])
                        item.update(situacao="RECUSADO", motivo=(
                            f"Mais de um arquivo do layout {item['formato']} para o dia {dia} na "
                            "mesma importação; envie só um."))
        return [l for l in linhas if l.dados.get("_arquivo") not in recusados]

    def gravar(self, linhas_graváveis, contexto: dict | None = None):
        """Um lote POR ARQUIVO, na ordem de envio; o resultado soma os lotes e
        guarda o resultado por arquivo (inclusive os recusados na prévia)."""
        from .fundo_service import garantir_fundo_geral
        from .importacao_lote_service import LinhaLote, ResultadoImportacaoLote, importar_lote
        from .validacao import RegraNegocioError

        garantir_fundo_geral()
        resumo = (contexto or {}).get("arquivos") or [
            {"indice": 0, "nome": "arquivo", "situacao": "ACEITO", "motivo": None}]
        varios = len(resumo) > 1
        total = ResultadoImportacaoLote(arquivo_origem=f"{len(resumo)} arquivo(s)")
        por_indice = {}
        # importacao-arquivos R17: arquivos de layout cadastrado (AUTOMATIZADO)
        # ANTES dos do modelo — o ajuste manual prevalece no mesmo dia, conta e
        # fundo; o resultado por arquivo segue a ordem de envio
        ordem = sorted(resumo, key=lambda a: (0 if a.get("seq_fonte") else 1, a["indice"]))
        for item in ordem:
            if item["situacao"] != "ACEITO":
                por_indice[item["indice"]] = {"nome": item["nome"], "recusado": item["motivo"]}
                continue
            sigla = None
            if item.get("seq_fonte"):
                from .importacao_saldo_layout import fonte_do_layout

                fonte, sigla = fonte_do_layout(item["seq_fonte"])
                if fonte is None:  # inativada entre a prévia e a confirmação
                    por_indice[item["indice"]] = {"nome": item["nome"], "recusado":
                                                  "O layout deste arquivo não está mais disponível."}
                    continue
            graváveis = [l for l in linhas_graváveis if l.dados.get("_arquivo", 0) == item["indice"]]
            lote = [
                LinhaLote(
                    cod_banco=l.dados["banco"], num_agencia=l.dados["agencia"],
                    num_conta=l.dados["conta"], cod_fundo=l.dados["cod_fundo"],
                    dsc_fundo=l.dados.get("dsc_fundo") or f"Fundo {l.dados['cod_fundo']}",
                    val_saldo=Decimal(l.dados["val_saldo"]),
                    val_aplicacoes=(None if l.dados["val_aplicacoes"] is None
                                    else Decimal(l.dados["val_aplicacoes"])),
                    val_resgates=(None if l.dados["val_resgates"] is None
                                  else Decimal(l.dados["val_resgates"])),
                    dat_saldo=date.fromisoformat(l.dados["dat_saldo"]),
                )
                for l in graváveis
            ]
            if not lote:
                por_indice[item["indice"]] = {"nome": item["nome"], "gravadas": 0}
                continue
            try:
                parcial = importar_lote(lote, dat_saldo_lote=relogio.hoje(), sigla_sistema=sigla,
                                        arquivo_origem=item["nome"])
            except RegraNegocioError as exc:  # ex.: sistema de origem inativado
                por_indice[item["indice"]] = {"nome": item["nome"], "recusado": exc.mensagem}
                continue
            total.linhas_inseridas += parcial.linhas_inseridas
            total.linhas_com_erro += parcial.linhas_com_erro
            total.saldos_com_movimentacao_mantida += parcial.saldos_com_movimentacao_mantida
            total.fundos_auto_cadastrados += parcial.fundos_auto_cadastrados
            for erro in parcial.detalhe_erros:
                # linha FÍSICA do arquivo (a do lote é a posição entre as
                # graváveis); o arquivo antes, só com mais de um
                fisica = graváveis[erro["linha"] - 1].dados.get("_exibe", {}).get("Linha", erro["linha"])
                onde = f"{item['nome']}, linha {fisica}" if varios else f"linha {fisica}"
                total.detalhe_erros.append({"linha": fisica, "mensagem": f"{onde}: {erro['mensagem']}",
                                            "formatado": True})
            por_indice[item["indice"]] = {"nome": item["nome"], "gravadas": parcial.linhas_inseridas}
        total.por_arquivo = [por_indice[i] for i in sorted(por_indice)]
        return total


class _AdapterLancamentos:
    """Importação de lançamentos (importacao-arquivos R9–R15): a prévia e a
    confirmação usam a MESMA análise (`importacao_lancamento_service`). O
    arquivo e a competência viajam no contexto do token; a confirmação refaz
    a análise sob a trava dos exercícios, com a opção "só as válidas"."""
    tipo = "lancamentos"

    def parse_validar(self, content: bytes, filename: str, contexto: dict | None = None) -> Preview:
        import base64
        from datetime import date

        from .importacao_lancamento_service import analisar

        contexto = contexto if contexto is not None else {}
        inicio = date.fromisoformat(contexto["competencia_inicio"])
        fim = date.fromisoformat(contexto["competencia_fim"])
        analise = analisar(content, filename, inicio, fim)
        contexto["arquivo_b64"] = base64.b64encode(content).decode("ascii")
        contexto["arquivo_nome"] = filename
        contexto["resumo"] = analise.resumo()
        colunas = ["Data", "Qualificador", "Conta", "Tipo", "Valor"]
        linhas = []
        for linha in sorted(analise.validas + analise.rejeitadas, key=lambda l: l.numero):
            c = linha.campos
            exibe = {"Data": c[0], "Qualificador": c[1], "Conta": f"{c[2]}/{c[3]}/{c[4]}",
                     "Tipo": c[5], "Valor": c[6]}
            if linha.motivos:
                linhas.append(LinhaPreview(linha.numero, "erro", " ".join(linha.motivos),
                                           {"_exibe": exibe}))
            elif linha.substituir:
                linhas.append(LinhaPreview(linha.numero, "aviso",
                                           "Substitui lançamento existente igual.",
                                           {"_exibe": exibe}))
            else:
                linhas.append(LinhaPreview(linha.numero, "ok", None, {"_exibe": exibe}))
        return Preview(tipo=self.tipo, arquivo=filename, colunas=colunas, linhas=linhas)

    def gravar(self, linhas_graváveis, contexto: dict | None = None):
        import base64
        from datetime import date

        from .importacao_lancamento_service import confirmar

        contexto = contexto or {}
        return confirmar(base64.b64decode(contexto["arquivo_b64"]), contexto["arquivo_nome"],
                         date.fromisoformat(contexto["competencia_inicio"]),
                         date.fromisoformat(contexto["competencia_fim"]),
                         somente_validas=bool(contexto.get("somente_validas")))


class _AdapterLoa:
    tipo = "loa"

    def parse_validar(self, content: bytes, filename: str, contexto: dict | None = None) -> Preview:
        from ..models import Loa
        from .loa_service import encontrar_qualificador as _encontrar_qualificador

        ano = int((contexto or {})["ano"])
        cabecalho, linhas = _ler_csv(content)
        idx = {i: _norm(c) for i, c in enumerate(cabecalho)}
        colunas = ["Qualificador", "Valor", "Status"]
        preview_linhas = []
        for n, row in enumerate(linhas, start=1):
            campos = {idx.get(i, str(i)): (row[i] if i < len(row) else "") for i in range(len(cabecalho))}
            ref = (campos.get("qualificador") or campos.get("num_qualificador")
                   or campos.get("dsc_qualificador") or "").strip()
            valor_raw = campos.get("valor") or "0"
            dados = {"ref": ref, "valor": str(valor_raw),
                     "_exibe": {"Qualificador": ref, "Valor": str(valor_raw)}}
            if not ref:
                preview_linhas.append(LinhaPreview(n, "erro", "Qualificador vazio", dados)); continue
            try:
                _dec(valor_raw)
            except (InvalidOperation, ValueError, AttributeError):
                preview_linhas.append(LinhaPreview(n, "erro", f"Valor inválido '{valor_raw}'", dados)); continue
            q = _encontrar_qualificador(ref)
            if q is None:
                preview_linhas.append(LinhaPreview(n, "erro", f"Qualificador '{ref}' não encontrado", dados)); continue
            existe = Loa.query.filter_by(num_ano=ano, seq_qualificador=q.seq_qualificador).first()
            if existe:
                preview_linhas.append(LinhaPreview(n, "aviso", "atualizará o valor existente do ano/qualificador", dados))
            else:
                preview_linhas.append(LinhaPreview(n, "ok", None, dados))
        return Preview(tipo=self.tipo, arquivo=filename, colunas=colunas, linhas=preview_linhas)

    def gravar(self, linhas_graváveis, contexto: dict | None = None):
        # do SERVIÇO, nunca da web (cadastros-nucleo R24 — camadas); o ano
        # vem do TOKEN do preview (R7), nunca de estado compartilhado
        from ..models.base import db
        from .loa_service import encontrar_qualificador as _encontrar_qualificador
        from .loa_service import upsert_loa as _upsert_loa

        ano = int((contexto or {})["ano"])
        n = 0
        for l in linhas_graváveis:
            q = _encontrar_qualificador(l.dados["ref"])
            if q is not None:
                _upsert_loa(ano, q.seq_qualificador, _dec(l.dados["valor"]))
                n += 1
        db.session.commit()
        return {"sucesso": n, "erros": []}


class _AdapterFontesRecurso:
    """Importação da tabela oficial de fontes/destinações da STN (F9.1).

    Layout: identificador;fonte;detalhamento;descricao;vinculada;grupo
    (detalhamento e grupo opcionais; vinculada = L/V). O exercício de
    vigência é fixado pela rota antes do parse (padrão do adapter da LOA).
    Fonte já existente na vigência vira AVISO e é ignorada na gravação —
    a importação nunca altera existente (spec fonte-recurso R2/R3).
    """

    tipo = "fontes_recurso"

    def parse_validar(self, content: bytes, filename: str, contexto: dict | None = None) -> Preview:
        from ..models import FonteRecurso
        from ..models.fonte_recurso import IDENTIFICADORES_EXERCICIO

        cabecalho, linhas = _ler_csv(content)
        idx = {i: _norm(c) for i, c in enumerate(cabecalho)}
        colunas = ["Código", "Descrição", "Vinculação", "Status"]

        exercicio = int((contexto or {})["exercicio"])
        existentes = {
            (f.cod_identificador_exercicio, f.cod_fonte_stn, f.cod_detalhamento)
            for f in FonteRecurso.query.filter_by(
                num_exercicio_vigencia=exercicio, ind_status='A').all()
        }

        preview_linhas = []
        for n, row in enumerate(linhas, start=1):
            campos = {idx.get(i, str(i)): (row[i] if i < len(row) else "") for i in range(len(cabecalho))}
            ident = (campos.get("identificador") or "1").strip()
            fonte = (campos.get("fonte") or "").strip()
            det = (campos.get("detalhamento") or "").strip() or None
            dsc = (campos.get("descricao") or "").strip()
            vinc = (campos.get("vinculada") or "V").strip().upper()
            grupo = (campos.get("grupo") or "").strip() or None
            codigo = f"{ident}.{fonte}" + (f".{det}" if det else "")
            dados = {"ident": ident, "fonte": fonte, "det": det or "", "dsc": dsc,
                     "vinc": vinc, "grupo": grupo or "",
                     "_exibe": {"Código": codigo, "Descrição": dsc,
                                "Vinculação": "livre" if vinc == "L" else "vinculada"}}

            if ident not in IDENTIFICADORES_EXERCICIO:
                preview_linhas.append(LinhaPreview(n, "erro", f"Identificador inválido '{ident}'", dados)); continue
            if not fonte.isdigit() or len(fonte) != 3:
                preview_linhas.append(LinhaPreview(n, "erro", f"Fonte STN inválida '{fonte}'", dados)); continue
            if not dsc:
                preview_linhas.append(LinhaPreview(n, "erro", "Descrição vazia", dados)); continue
            if vinc not in ("L", "V"):
                preview_linhas.append(LinhaPreview(n, "erro", f"Vinculação inválida '{vinc}'", dados)); continue
            if (ident, fonte, det) in existentes:
                preview_linhas.append(LinhaPreview(
                    n, "aviso", "já existe nesta vigência — será ignorada (nunca altera existente)", dados))
            else:
                preview_linhas.append(LinhaPreview(n, "ok", None, dados))
        return Preview(tipo=self.tipo, arquivo=filename, colunas=colunas, linhas=preview_linhas)

    def gravar(self, linhas_graváveis, contexto: dict | None = None):
        from ..models.fonte_recurso import ORIGEM_STN
        from .fonte_recurso_service import criar_fonte
        from .validacao import RegraNegocioError

        exercicio = int((contexto or {})["exercicio"])
        n = 0
        for l in linhas_graváveis:
            try:
                criar_fonte(
                    l.dados["ident"], l.dados["fonte"], l.dados["dsc"],
                    exercicio, vinculada=l.dados["vinc"],
                    detalhamento=l.dados["det"] or None,
                    grupo_destinacao=l.dados["grupo"] or None,
                    origem=ORIGEM_STN,
                )
                n += 1
            except RegraNegocioError:
                continue  # linha de aviso (duplicada) — ignorada, nunca altera
        return {"sucesso": n, "erros": []}


registrar_adapter("saldos", _AdapterSaldos())
registrar_adapter("lancamentos", _AdapterLancamentos())
registrar_adapter("loa", _AdapterLoa())
registrar_adapter("fontes_recurso", _AdapterFontesRecurso())

class _AdapterProgramacao:
    """Importação do decreto de programação de desembolso (F7.3b).

    Layout: mes;orgao;valor;ato e, opcionais, qualificador;fonte (códigos:
    "2.1.1", "1.500") — o ano é fixado pela rota (padrão da LOA). Revisão da
    mesma chave inativa a anterior (nunca sobrescreve).
    """

    tipo = "programacao"

    def parse_validar(self, content: bytes, filename: str, contexto: dict | None = None) -> Preview:
        from ..models import Orgao

        cabecalho, linhas = _ler_csv(content)
        idx = {i: _norm(c) for i, c in enumerate(cabecalho)}
        colunas = ["Mês", "Órgão", "Valor", "Ato", "Qualificador", "Fonte", "Status"]
        orgaos = {o.cod_orgao for o in Orgao.query.filter_by(ind_status='A').all()}
        ano = int((contexto or {}).get("ano") or 0)
        if not ano:
            raise RegraNegocioError("Ano da programação não informado.")

        preview_linhas = []
        for n, row in enumerate(linhas, start=1):
            campos = {idx.get(i, str(i)): (row[i] if i < len(row) else "") for i in range(len(cabecalho))}
            mes_raw = (campos.get("mes") or "").strip()
            orgao_raw = (campos.get("orgao") or "").strip()
            valor_raw = campos.get("valor") or ""
            ato = (campos.get("ato") or "").strip()
            qual_raw = (campos.get("qualificador") or "").strip()
            fonte_raw = (campos.get("fonte") or "").strip()
            dados = {"mes": mes_raw, "orgao": orgao_raw, "valor": str(valor_raw),
                     "ato": ato, "qualificador": qual_raw, "fonte": fonte_raw,
                     "_exibe": {"Mês": mes_raw, "Órgão": orgao_raw,
                                "Valor": str(valor_raw), "Ato": ato,
                                "Qualificador": qual_raw, "Fonte": fonte_raw}}
            if not mes_raw.isdigit() or not (1 <= int(mes_raw) <= 12):
                preview_linhas.append(LinhaPreview(n, "erro", f"Mês inválido '{mes_raw}'", dados)); continue
            if not orgao_raw.isdigit() or int(orgao_raw) not in orgaos:
                preview_linhas.append(LinhaPreview(n, "erro", f"Órgão '{orgao_raw}' não cadastrado", dados)); continue
            if not ato:
                preview_linhas.append(LinhaPreview(n, "erro", "Referência do ato vazia", dados)); continue
            try:
                if _dec(valor_raw) <= 0:
                    preview_linhas.append(LinhaPreview(n, "erro", "Valor deve ser positivo", dados)); continue
            except (InvalidOperation, ValueError, AttributeError):
                preview_linhas.append(LinhaPreview(n, "erro", f"Valor inválido '{valor_raw}'", dados)); continue
            try:  # R21: qualificador e fonte opcionais, validados como na tela
                dados["seq_qualificador"] = _qualificador_da_cota(qual_raw, ano)
                dados["seq_fonte_recurso"] = _fonte_da_cota(fonte_raw, ano)
            except RegraNegocioError as exc:
                preview_linhas.append(LinhaPreview(n, "erro", str(exc), dados)); continue
            preview_linhas.append(LinhaPreview(n, "ok", None, dados))
        return Preview(tipo=self.tipo, arquivo=filename, colunas=colunas, linhas=preview_linhas)

    def gravar(self, linhas_graváveis, contexto: dict | None = None):
        from .programacao_service import registrar_cota

        from ..models.base import db

        ano = int((contexto or {})["ano"])
        n = 0
        try:  # tudo ou nada: uma linha recusada na confirmação desfaz as outras
            for l in linhas_graváveis:
                registrar_cota(ano, int(l.dados["mes"]), int(l.dados["orgao"]),
                               _dec(l.dados["valor"]), l.dados["ato"],
                               seq_qualificador=l.dados.get("seq_qualificador"),
                               seq_fonte_recurso=l.dados.get("seq_fonte_recurso"),
                               commit=False)
                n += 1
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        return {"sucesso": n, "erros": []}


def _qualificador_da_cota(codigo: str, ano: int) -> int | None:
    """Código do qualificador na planilha → seq no plano do ano da cota,
    validado como na tela (ativo, despesa)."""
    if not codigo:
        return None
    from ..models import Qualificador
    from .programacao_service import _validar_qualificador
    from .qualificador_service import resolver_exercicio_do_plano

    q = Qualificador.query.filter_by(num_qualificador=codigo, ind_status='A',
                                     num_ano_exercicio=resolver_exercicio_do_plano(ano)).first()
    if q is None:
        raise RegraNegocioError(f"Qualificador '{codigo}' não cadastrado no plano de {ano}.")
    _validar_qualificador(q.seq_qualificador, ano)
    return q.seq_qualificador


def _fonte_da_cota(codigo: str, ano: int) -> int | None:
    """Código completo da fonte ("1.500"; o Excel pt-BR grava "1500") → seq da
    fonte ativa vigente no ano (regra única: `programacao_service.fonte_do_ano`)."""
    if not codigo:
        return None
    from .programacao_service import fonte_do_ano

    normalizado = codigo
    if "." not in codigo and codigo.isdigit() and len(codigo) >= 4:
        normalizado = f"{codigo[0]}.{codigo[1:4]}" + (f".{codigo[4:]}" if len(codigo) > 4 else "")
    fonte = fonte_do_ano(normalizado, ano)
    if fonte is None:
        raise RegraNegocioError(f"Fonte '{codigo}' não cadastrada.")
    return fonte.seq_fonte_recurso


registrar_adapter("programacao", _AdapterProgramacao())


class _AdapterDotacao:
    """Importação da dotação inicial (F8.1).

    Layout: qualificador;valor — o ano é fixado pela rota (padrão da
    programação). Créditos adicionais NÃO entram por aqui: são eventos com
    ato obrigatório, registrados um a um pela tela.
    """

    tipo = "dotacao"

    def parse_validar(self, content: bytes, filename: str, contexto: dict | None = None) -> Preview:
        from ..models import Qualificador

        cabecalho, linhas = _ler_csv(content)
        idx = {i: _norm(c) for i, c in enumerate(cabecalho)}
        colunas = ["Qualificador", "Valor", "Status"]
        folhas = {q.num_qualificador: q for q in Qualificador.query.filter_by(ind_status='A').all()
                  if q.is_folha() and q.tipo_fluxo == 'despesa'}

        preview_linhas = []
        for n, row in enumerate(linhas, start=1):
            campos = {idx.get(i, str(i)): (row[i] if i < len(row) else "") for i in range(len(cabecalho))}
            qual_raw = (campos.get("qualificador") or "").strip()
            valor_raw = campos.get("valor") or ""
            dados = {"qualificador": qual_raw, "valor": str(valor_raw),
                     "_exibe": {"Qualificador": qual_raw, "Valor": str(valor_raw)}}
            if qual_raw not in folhas:
                preview_linhas.append(LinhaPreview(n, "erro", f"Qualificador '{qual_raw}' não é folha ativa de despesa", dados)); continue
            try:
                if _dec(valor_raw) < 0:
                    preview_linhas.append(LinhaPreview(n, "erro", "Valor não pode ser negativo", dados)); continue
            except (InvalidOperation, ValueError, AttributeError):
                preview_linhas.append(LinhaPreview(n, "erro", f"Valor inválido '{valor_raw}'", dados)); continue
            dados["seq_qualificador"] = folhas[qual_raw].seq_qualificador
            preview_linhas.append(LinhaPreview(n, "ok", None, dados))
        return Preview(tipo=self.tipo, arquivo=filename, colunas=colunas, linhas=preview_linhas)

    def gravar(self, linhas_graváveis, contexto: dict | None = None):
        # Lote ATÔMICO (R8): savepoint por linha coleta os erros sem sujar a
        # sessão; QUALQUER erro desfaz o lote inteiro — carga parcial de
        # dotação mentiria no funil orçamentário.
        from ..models.base import db
        from .dotacao_service import criar_dotacao
        from .validacao import RegraNegocioError

        # Sem savepoint (não confiável no pysqlite — ver models/base.py):
        # as validações do serviço levantam ANTES do add/flush, então o
        # try/except por linha não suja a sessão; erro inesperado pós-flush
        # interrompe a coleta e o rollback final desfaz tudo igual.
        ano = int((contexto or {})["ano"])
        n = 0
        erros = []
        for l in linhas_graváveis:
            try:
                criar_dotacao(ano, int(l.dados["seq_qualificador"]),
                              _dec(l.dados["valor"]), commit=False)
                n += 1
            except RegraNegocioError as exc:  # dotação repetida na planilha…
                erros.append(f"linha {l.numero}: {exc}")
            except Exception as exc:  # falha de flush — sessão inutilizada
                erros.append(f"linha {l.numero}: {exc}")
                break
        if erros:
            db.session.rollback()
            return {"sucesso": 0, "erros": erros}
        db.session.commit()
        return {"sucesso": n, "erros": []}


registrar_adapter("dotacao", _AdapterDotacao())


_VALOR_REPASSE = re.compile(r"^-?(\d{1,3}(\.\d{3})+|\d{1,14})(,\d{1,2})?$|^-?\d{1,14}\.\d{1,2}$", re.ASCII)


class _AdapterRepasse:
    """Repasses por planilha CSV (desembolso R95; CH-49b).

    Layout: mes;orgao;valor — o ano é fixado pela rota. Valor com sinal (o
    estorno é negativo); linhas da mesma chave somam. Mês 13 em diante é o de
    encerramento: aviso, não gravado. Órgão sem beneficiário ativo: erro.
    Substitui só as chaves que traz (origem planilha). Uma linha com erro
    invalida a CHAVE inteira (a soma ficaria incompleta — revisão M1).
    """

    tipo = "repasse"

    @staticmethod
    def _utf8(content: bytes) -> bytes:
        """CSV salvo pelo Excel em Windows-1252 também é aceito (revisão A1)."""
        try:
            content.decode("utf-8-sig")
            return content
        except UnicodeDecodeError:
            return content.decode("cp1252", errors="replace").encode("utf-8")

    def parse_validar(self, content: bytes, filename: str, contexto: dict | None = None) -> Preview:
        from .repasse_service import beneficiarios_por_orgao

        cabecalho, linhas = _ler_csv(self._utf8(content))
        idx = {i: _norm(c) for i, c in enumerate(cabecalho)}
        colunas = ["Mês", "Órgão", "Valor", "Status"]
        beneficiarios = beneficiarios_por_orgao()
        preview_linhas = []
        chaves_com_erro, por_chave = set(), {}
        for n, row in enumerate(linhas, start=1):
            campos = {idx.get(i, str(i)): (row[i] if i < len(row) else "") for i in range(len(cabecalho))}
            mes_raw = (campos.get("mes") or "").strip()
            orgao_raw = (campos.get("orgao") or "").strip()
            valor_raw = (campos.get("valor") or "").strip()
            dados = {"mes": mes_raw, "orgao": orgao_raw, "valor": valor_raw,
                     "_exibe": {"Mês": mes_raw, "Órgão": orgao_raw, "Valor": valor_raw}}
            chave = (mes_raw.lstrip("0"), orgao_raw.lstrip("0"))
            por_chave.setdefault(chave, []).append(len(preview_linhas))
            if not (mes_raw.isascii() and mes_raw.isdigit()) or len(mes_raw) > 2 or int(mes_raw) == 0:
                preview_linhas.append(LinhaPreview(n, "erro", f"Mês inválido '{mes_raw[:10]}'", dados)); continue
            if int(mes_raw) > 12:
                preview_linhas.append(LinhaPreview(n, "aviso", "mês de encerramento: ignorada", dados)); continue
            if not (orgao_raw.isascii() and orgao_raw.isdigit()) or len(orgao_raw) > 9 \
                    or int(orgao_raw) not in beneficiarios:
                chaves_com_erro.add(chave)
                preview_linhas.append(LinhaPreview(
                    n, "erro", f"Órgão {orgao_raw[:20]} sem beneficiário de repasse ativo", dados)); continue
            if not _VALOR_REPASSE.match(valor_raw):   # revisão B4: formato estrito, até 2 casas
                chaves_com_erro.add(chave)
                preview_linhas.append(LinhaPreview(n, "erro", f"Valor inválido '{valor_raw[:30]}'", dados)); continue
            dados["seq_beneficiario"] = beneficiarios[int(orgao_raw)].seq_beneficiario_repasse
            dados["valor"] = str(_dec(valor_raw))
            preview_linhas.append(LinhaPreview(n, "ok", None, dados))
        for chave in chaves_com_erro:   # revisão M1: a chave com erro não grava parte das linhas
            for i in por_chave[chave]:
                if preview_linhas[i].status == "ok":
                    preview_linhas[i] = LinhaPreview(
                        preview_linhas[i].numero, "erro",
                        "Outra linha do mesmo mês e órgão tem erro: a soma ficaria incompleta",
                        preview_linhas[i].dados)
        return Preview(tipo=self.tipo, arquivo=filename, colunas=colunas, linhas=preview_linhas)

    def gravar(self, linhas_graváveis, contexto: dict | None = None):
        # Lote ATÔMICO: a soma por chave e a gravação idempotente numa transação
        import logging

        from ..models.base import db
        from ..models.repasse import ORIGEM_PLANILHA
        from .repasse_service import beneficiarios_por_orgao, gravar_repasses, somar
        from .validacao import RegraNegocioError

        ano = int((contexto or {})["ano"])
        validas = [l for l in linhas_graváveis if l.status == "ok"]   # revisão M2: aviso não grava
        ativos = {b.seq_beneficiario_repasse for b in beneficiarios_por_orgao().values()}
        inativos = sorted({l.numero for l in validas if int(l.dados["seq_beneficiario"]) not in ativos})
        if inativos:   # revisão B1: beneficiário inativado entre a prévia e a confirmação
            return {"sucesso": 0, "erros": [f"linha {n}: beneficiário de repasse inativado depois da prévia"
                                            for n in inativos]}
        try:
            somas = somar((int(l.dados["mes"]), int(l.dados["seq_beneficiario"]), _dec(l.dados["valor"]))
                          for l in validas)
            resultado = gravar_repasses(ano, somas, ORIGEM_PLANILHA)
        except RegraNegocioError as exc:
            db.session.rollback()
            return {"sucesso": 0, "erros": [exc.mensagem]}
        except Exception:   # noqa: BLE001 — qualquer falha desfaz o lote; o detalhe vai ao log (revisão M4)
            db.session.rollback()
            logging.getLogger(__name__).exception("falha ao gravar repasses por planilha")
            return {"sucesso": 0, "erros": ["Não foi possível gravar os repasses; nada foi gravado."]}
        db.session.commit()
        return {"sucesso": resultado.incluidas + resultado.alteradas + resultado.removidas, "erros": []}


registrar_adapter("repasse", _AdapterRepasse())


class _AdapterExecucao:
    """Importação da execução orçamentária E/L/P (F8.2).

    Layout: estagio;numero;pai;orgao;qualificador;fonte;valor;data — `pai` é
    o número do documento do estágio anterior no MESMO ano (vazio para E);
    `fonte` é o código STN cru (desconhecida → auto-cadastro pendente, F9.1).
    O ano é fixado pela rota. A ORDEM das linhas importa (o pai precisa
    existir antes do filho — E antes de L antes de P).
    """

    tipo = "execucao"

    def parse_validar(self, content: bytes, filename: str, contexto: dict | None = None) -> Preview:
        from ..models import Orgao, Qualificador

        cabecalho, linhas = _ler_csv(content)
        idx = {i: _norm(c) for i, c in enumerate(cabecalho)}
        colunas = ["Estágio", "Número", "Pai", "Órgão", "Qualificador",
                   "Fonte", "Valor", "Data", "Status"]
        orgaos = {o.cod_orgao for o in Orgao.query.filter_by(ind_status='A').all()}
        folhas = {q.num_qualificador: q for q in Qualificador.query.filter_by(ind_status='A').all()
                  if q.is_folha() and q.tipo_fluxo == 'despesa'}

        preview_linhas = []
        for n, row in enumerate(linhas, start=1):
            campos = {idx.get(i, str(i)): (row[i] if i < len(row) else "") for i in range(len(cabecalho))}
            estagio = (campos.get("estagio") or "").strip().upper()
            numero = (campos.get("numero") or "").strip()
            pai = (campos.get("pai") or "").strip()
            orgao_raw = (campos.get("orgao") or "").strip()
            qual_raw = (campos.get("qualificador") or "").strip()
            fonte = (campos.get("fonte") or "").strip()
            valor_raw = campos.get("valor") or ""
            data_raw = (campos.get("data") or "").strip()
            dados = {"estagio": estagio, "numero": numero, "pai": pai,
                     "orgao": orgao_raw, "qualificador": qual_raw,
                     "fonte": fonte, "valor": str(valor_raw), "data": data_raw,
                     "_exibe": {"Estágio": estagio, "Número": numero, "Pai": pai,
                                "Órgão": orgao_raw, "Qualificador": qual_raw,
                                "Fonte": fonte, "Valor": str(valor_raw), "Data": data_raw}}
            if estagio not in ('E', 'L', 'P'):
                preview_linhas.append(LinhaPreview(n, "erro", f"Estágio inválido '{estagio}'", dados)); continue
            if not numero:
                preview_linhas.append(LinhaPreview(n, "erro", "Número do documento vazio", dados)); continue
            if estagio != 'E' and not pai:
                preview_linhas.append(LinhaPreview(n, "erro", "Documento-pai obrigatório para L/P", dados)); continue
            if not orgao_raw.isdigit() or int(orgao_raw) not in orgaos:
                preview_linhas.append(LinhaPreview(n, "erro", f"Órgão '{orgao_raw}' não cadastrado", dados)); continue
            if qual_raw not in folhas:
                preview_linhas.append(LinhaPreview(n, "erro", f"Qualificador '{qual_raw}' não é folha ativa de despesa", dados)); continue
            try:
                if _dec(valor_raw) <= 0:
                    preview_linhas.append(LinhaPreview(n, "erro", "Valor deve ser positivo", dados)); continue
            except (InvalidOperation, ValueError, AttributeError):
                preview_linhas.append(LinhaPreview(n, "erro", f"Valor inválido '{valor_raw}'", dados)); continue
            try:
                date.fromisoformat(data_raw)
            except ValueError:
                preview_linhas.append(LinhaPreview(n, "erro", f"Data inválida '{data_raw}'", dados)); continue
            dados["seq_qualificador"] = folhas[qual_raw].seq_qualificador
            preview_linhas.append(LinhaPreview(n, "ok", None, dados))
        return Preview(tipo=self.tipo, arquivo=filename, colunas=colunas, linhas=preview_linhas)

    def gravar(self, linhas_graváveis, contexto: dict | None = None):
        # Lote ATÔMICO (R8): falha no meio de uma planilha E/L/P deixava a
        # carga pela metade — o funil exibia um estado que nunca existiu.
        # Savepoint por linha coleta TODOS os erros; qualquer erro desfaz o
        # lote inteiro (sucesso 0), sem erros um único commit.
        from ..models.base import db
        from .execucao_orcamentaria_service import registrar_documento
        from .fonte_recurso_service import obter_ou_criar_pendente
        from .validacao import RegraNegocioError

        ano = int((contexto or {})["ano"])

        # Fontes ANTES do laço atômico: o auto-cadastro pendente (F9.1)
        # comita por dentro — dentro do savepoint ele fecharia a transação do
        # lote. Catálogo é idempotente e inofensivo se o lote falhar depois:
        # não é a carga, é dimensão.
        for codigo in {l.dados["fonte"] for l in linhas_graváveis if l.dados["fonte"]}:
            try:
                obter_ou_criar_pendente(codigo, ano)
            except Exception:
                pass  # código imprestável falha na linha, com mensagem própria

        # Sem savepoint (não confiável no pysqlite — ver models/base.py):
        # as validações do serviço levantam ANTES do add/flush; erro de
        # negócio não suja a sessão e a coleta continua. Falha de flush
        # interrompe; o rollback final desfaz o lote igual.
        n = 0
        erros = []
        for l in linhas_graváveis:
            try:
                registrar_documento(
                    cod_estagio=l.dados["estagio"], num_documento=l.dados["numero"],
                    num_ano=ano, cod_orgao=int(l.dados["orgao"]),
                    seq_qualificador=int(l.dados["seq_qualificador"]),
                    val_documento=_dec(l.dados["valor"]),
                    dat_documento=date.fromisoformat(l.dados["data"]),
                    codigo_fonte=l.dados["fonte"] or None,
                    num_documento_pai=l.dados["pai"] or None,
                    commit=False)
                n += 1
            except RegraNegocioError as exc:  # pai ausente, estouro, duplicado…
                erros.append(f"linha {l.numero}: {exc}")
            except Exception as exc:  # falha de flush — sessão inutilizada
                erros.append(f"linha {l.numero}: {exc}")
                break
        if erros:
            db.session.rollback()
            return {"sucesso": 0, "erros": erros}
        db.session.commit()
        return {"sucesso": n, "erros": []}


registrar_adapter("execucao", _AdapterExecucao())


class _AdapterDisponibilidadeContabil:
    """Importação da disponibilidade contábil por fonte (F9.4).

    Layout: fonte;valor — a data de referência é fixada pela rota. Fonte
    desconhecida → auto-cadastro pendente (F9.1). Valor pode ser NEGATIVO
    (a contabilidade pode reportar insuficiência). Revisão da mesma
    (data, fonte) inativa a anterior.
    """

    tipo = "disponibilidade_contabil"

    def parse_validar(self, content: bytes, filename: str, contexto: dict | None = None) -> Preview:
        cabecalho, linhas = _ler_csv(content)
        idx = {i: _norm(c) for i, c in enumerate(cabecalho)}
        colunas = ["Fonte", "Valor", "Status"]

        preview_linhas = []
        for n, row in enumerate(linhas, start=1):
            campos = {idx.get(i, str(i)): (row[i] if i < len(row) else "") for i in range(len(cabecalho))}
            fonte = (campos.get("fonte") or "").strip()
            valor_raw = campos.get("valor") or ""
            dados = {"fonte": fonte, "valor": str(valor_raw),
                     "_exibe": {"Fonte": fonte, "Valor": str(valor_raw)}}
            if not fonte:
                preview_linhas.append(LinhaPreview(n, "erro", "Código da fonte vazio", dados)); continue
            try:
                _dec(valor_raw)
            except (InvalidOperation, ValueError, AttributeError):
                preview_linhas.append(LinhaPreview(n, "erro", f"Valor inválido '{valor_raw}'", dados)); continue
            preview_linhas.append(LinhaPreview(n, "ok", None, dados))
        return Preview(tipo=self.tipo, arquivo=filename, colunas=colunas, linhas=preview_linhas)

    def gravar(self, linhas_graváveis, contexto: dict | None = None):
        from .conciliacao_fonte_service import registrar_disponibilidade

        data = date.fromisoformat((contexto or {})["data"])
        n = 0
        erros = []
        for l in linhas_graváveis:
            try:
                registrar_disponibilidade(data, l.dados["fonte"],
                                          _dec(l.dados["valor"]))
                n += 1
            except Exception as exc:
                erros.append(f"linha {l.numero}: {exc}")
        return {"sucesso": n, "erros": erros}


registrar_adapter("disponibilidade_contabil", _AdapterDisponibilidadeContabil())




_AMBIGUO = re.compile(r"-?\d{1,3}(?:\.\d{3})+", re.ASCII)
_MILHAR_E_DECIMAL = re.compile(r"(-?)(\d{1,3}(?:\.\d{3})+),(\d+)", re.ASCII)
_SIMPLES = re.compile(r"(-?)(\d+)(?:[.,](\d+))?", re.ASCII)


def valor_da_planilha_de_previsao(texto: str) -> Decimal:
    """Valor da planilha de previsão (previsao R45 — porte do parser da
    referência), sem o `_dec` frouxo dos outros adaptadores:

    - "1.000" (milhar sem decimal) é AMBÍGUO — mil ou um?;
    - aceita "1.000,00" (milhar com vírgula decimal) e "1000", "1000,5",
      "1000.5" (sem milhar); o resto ("1E3", "1,000.00") é inválido;
    - no máximo duas casas decimais.
    Levanta `ValueError` com a mensagem para o usuário.
    """
    limpo = (texto or "").replace(" ", "")  # só o espaço, como a referência
    if _AMBIGUO.fullmatch(limpo):
        raise ValueError(f"Valor ambíguo '{texto}': use 1000 ou 1.000,00.")
    casou = _MILHAR_E_DECIMAL.fullmatch(limpo)
    if casou:
        sinal, inteiro, decimal = casou.group(1), casou.group(2).replace(".", ""), casou.group(3)
    else:
        casou = _SIMPLES.fullmatch(limpo)
        if not casou:
            raise ValueError(f"Valor inválido '{texto}'.")
        sinal, inteiro, decimal = casou.group(1), casou.group(2), casou.group(3)
    if decimal and len(decimal) > 2:
        raise ValueError(f"Valor com mais de duas casas decimais '{texto}'.")
    return Decimal(f"{sinal}{inteiro}.{decimal or '0'}")


class _AdapterPrevisaoSetorial:
    """Proposta de previsão enviada em planilha (previsao RN25).

    Layout: codigo;mes;valor (coluna `descricao` opcional, ignorada) — valor
    MENSAL em magnitude (o sinal vem da receita/despesa). O cenário vem do
    contexto da rota. Cada folha vira marcação PRÓPRIA `VALOR_FIXO` mensal:
    não é um caminho paralelo de dados — o número segue o mesmo fluxo até a
    versão publicada. Mês ausente de uma rubrica vale zero (aviso no preview).
    """

    tipo = "previsao_setorial"

    def parse_validar(self, content: bytes, filename: str, contexto: dict | None = None) -> Preview:
        from ..models import Qualificador, SimuladorCenario
        from .metodo_qualificador_service import exercicio_do_cenario

        cenario = SimuladorCenario.query.get(int((contexto or {})["seq_cenario"]))
        exercicio = exercicio_do_cenario(cenario)
        setor = cenario.seq_setor_previsao
        memo_setor: dict = {}
        if setor is not None:
            from .setor_previsao_service import no_no_recorte

        from .catalogo_metodos_service import exigir_metodo_ativo
        from .metodo_qualificador_service import VALOR_FIXO
        from .validacao import RegraNegocioError

        try:  # R45: a planilha grava VALOR_FIXO — inativo recusa já na prévia
            exigir_metodo_ativo(VALOR_FIXO)
            inativo = None
        except RegraNegocioError as exc:
            inativo = str(exc)
        cabecalho, linhas = _ler_csv(content)
        idx = {i: _norm(c) for i, c in enumerate(cabecalho)}
        colunas = ["Código", "Mês", "Valor", "Status"]
        vistos: set = set()
        meses_por_codigo: dict = {}
        preview_linhas = []
        for n, row in enumerate(linhas, start=1):
            campos = {idx.get(i, str(i)): (row[i] if i < len(row) else "") for i in range(len(cabecalho))}
            codigo = (campos.get("codigo") or "").strip()
            mes_raw = (campos.get("mes") or "").strip()
            valor_raw = (campos.get("valor") or "").strip()
            dados = {"codigo": codigo, "mes": mes_raw, "valor": valor_raw,
                     "_exibe": {"Código": codigo, "Mês": mes_raw, "Valor": valor_raw}}
            if inativo:
                preview_linhas.append(LinhaPreview(n, "erro", inativo, dados)); continue
            q = (Qualificador.query.filter_by(num_qualificador=codigo, ind_status='A',
                                              num_ano_exercicio=exercicio).first()
                 if exercicio is not None else
                 Qualificador.query.filter_by(num_qualificador=codigo, ind_status='A').first())
            if q is None:
                preview_linhas.append(LinhaPreview(n, "erro", f"Qualificador '{codigo}' não existe no plano de {exercicio}", dados)); continue
            if not q.is_folha():
                preview_linhas.append(LinhaPreview(n, "erro", f"{codigo} não é folha — informe as rubricas de lançamento.", dados)); continue
            if q.tipo_fluxo not in ('receita', 'despesa'):  # R45: natureza pela árvore
                preview_linhas.append(LinhaPreview(n, "erro", f"{codigo} não é rubrica de receita nem de despesa.", dados)); continue
            if setor is not None and not no_no_recorte(q, setor, memo_setor):
                preview_linhas.append(LinhaPreview(n, "erro", f"{codigo} está fora do recorte do setor do cenário", dados)); continue
            if not mes_raw.isdigit() or not (1 <= int(mes_raw) <= 12):
                preview_linhas.append(LinhaPreview(n, "erro", f"Mês inválido '{mes_raw}': informe de 1 a 12.", dados)); continue
            if not valor_raw:
                preview_linhas.append(LinhaPreview(n, "erro", "Valor em branco.", dados)); continue
            try:
                valor = valor_da_planilha_de_previsao(valor_raw)
            except ValueError as exc:
                preview_linhas.append(LinhaPreview(n, "erro", str(exc), dados)); continue
            if valor < 0:
                preview_linhas.append(LinhaPreview(n, "erro", "Valor negativo — informe a magnitude (o sinal vem da receita/despesa).", dados)); continue
            dados["valor_normalizado"] = str(valor)
            chave = (codigo, int(mes_raw))
            if chave in vistos:
                preview_linhas.append(LinhaPreview(n, "erro", f"Mês {mes_raw} de {codigo} repetido no arquivo", dados)); continue
            vistos.add(chave)
            meses_por_codigo.setdefault(codigo, set()).add(int(mes_raw))
            dados["seq_qualificador"] = q.seq_qualificador
            preview_linhas.append(LinhaPreview(n, "ok", None, dados))
        for linha in preview_linhas:
            meses = meses_por_codigo.get(linha.dados.get("codigo"))
            if linha.status == "ok" and meses is not None and len(meses) < 12:
                linha.status = "aviso"
                linha.mensagem = f"{12 - len(meses)} mês(es) de {linha.dados['codigo']} ausente(s) — valem zero"
        return Preview(tipo=self.tipo, arquivo=filename, colunas=colunas, linhas=preview_linhas)

    def gravar(self, linhas_graváveis, contexto: dict | None = None):
        from .metodo_qualificador_service import VALOR_FIXO, definir_marcacao

        seq_cenario = int((contexto or {})["seq_cenario"])
        por_folha: dict = {}
        for l in linhas_graváveis:
            por_folha.setdefault(int(l.dados["seq_qualificador"]), {})[l.dados["mes"]] = str(
                l.dados.get("valor_normalizado") or valor_da_planilha_de_previsao(l.dados["valor"]))
        for seq_qualificador, valores in por_folha.items():
            definir_marcacao(seq_cenario, seq_qualificador, VALOR_FIXO,
                             {"valores_mensais": valores})
        return {"sucesso": len(por_folha), "erros": []}


registrar_adapter("previsao_setorial", _AdapterPrevisaoSetorial())


class _AdapterFeriados:
    """Importação de feriados (cadastros-nucleo R33, change criar-calendario-bancario).

    Layout: data;descricao;abrangencia;bancario — data `dd/mm/aaaa` ou ISO,
    abrangência N/E/M, bancário S/N (vazio = S). A prévia aplica as MESMAS
    validações da inclusão (`calendario_bancario_service.validar_feriado`),
    inclusive a duplicidade com feriado ativo; o lote é atômico.
    """

    tipo = "feriados"

    def parse_validar(self, content: bytes, filename: str, contexto: dict | None = None) -> Preview:
        from .calendario_bancario_service import validar_feriado
        from .lancamento_service import ler_data_da_planilha
        from .validacao import RegraNegocioError

        cabecalho, linhas = _ler_csv(content)
        idx = {i: _norm(c) for i, c in enumerate(cabecalho)}
        colunas = ["Data", "Descrição", "Abrangência", "Bancário", "Status"]
        vistos = set()
        preview_linhas = []
        for n, row in enumerate(linhas, start=1):
            campos = {idx.get(i, str(i)): (row[i] if i < len(row) else "") for i in range(len(cabecalho))}
            data_raw = (campos.get("data") or "").strip()
            dsc = (campos.get("descricao") or "").strip()
            abr = (campos.get("abrangencia") or "").strip().upper()
            banc = (campos.get("bancario") or "S").strip().upper() or "S"
            dados = {"data": data_raw, "descricao": dsc, "abrangencia": abr, "bancario": banc,
                     "_exibe": {"Data": data_raw, "Descrição": dsc, "Abrangência": abr,
                                "Bancário": banc}}
            try:
                dia = ler_data_da_planilha(data_raw)
                validar_feriado(dia, dsc, abr)
                if banc not in ("S", "N"):
                    raise RegraNegocioError(f"Bancário '{banc}' inválido — use S ou N")
                if (dia, abr) in vistos:
                    raise RegraNegocioError("Feriado repetido na planilha (mesma data e abrangência)")
            except RegraNegocioError as exc:
                preview_linhas.append(LinhaPreview(n, "erro", exc.mensagem, dados))
                continue
            vistos.add((dia, abr))
            dados["data_iso"] = dia.isoformat()
            preview_linhas.append(LinhaPreview(n, "ok", None, dados))
        return Preview(tipo=self.tipo, arquivo=filename, colunas=colunas, linhas=preview_linhas)

    def gravar(self, linhas_graváveis, contexto: dict | None = None):
        from ..models.base import db
        from .calendario_bancario_service import criar_feriado
        from .validacao import RegraNegocioError

        n, erros = 0, []
        for l in linhas_graváveis:
            try:
                criar_feriado(date.fromisoformat(l.dados["data_iso"]), l.dados["descricao"],
                              l.dados["abrangencia"], l.dados["bancario"] == "S", commit=False)
                n += 1
            except RegraNegocioError as exc:
                erros.append(f"linha {l.numero}: {exc.mensagem}")
            except Exception:  # falha de flush — sessão inutilizada
                erros.append(f"linha {l.numero}: erro inesperado ao gravar")
                break
        if erros:
            db.session.rollback()
            return {"sucesso": 0, "erros": erros}
        db.session.commit()
        return {"sucesso": n, "erros": []}


registrar_adapter("feriados", _AdapterFeriados())


class _AdapterPosicaoContabil:
    """Posição contábil por conta de UM dia (change
    `registrar-posicao-contabil-por-conta`): data fixada pela rota; a
    confirmação REFAZ a análise do arquivo (guardado no token) e o serviço
    é a única validação — inclusive da inativação das chaves ausentes."""

    tipo = "posicao_contabil"
    OBRIGATORIAS = ("banco", "agencia", "conta", "fonte", "conta_corrente", "aplicacao")
    OPCIONAIS = ("unidade_gestora", "total", "sigla_unidade_gestora", "nome_conta", "nome_fonte")
    COLUNAS = ["Linha", "Banco", "Agência", "Conta", "Fonte", "UG", "Conta corrente",
               "Aplicação", "Total", "Ação"]

    def _ler(self, content: bytes):
        from .importacao_saldo_arquivos import numero_br
        from .posicao_contabil_service import LinhaPosicao
        from .validacao import RegraNegocioError

        try:
            texto = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise RegraNegocioError("Arquivo ilegível: use UTF-8.") from None
        try:
            linhas = [(n, row) for n, row in enumerate(
                csv.reader(StringIO(texto), delimiter=";", quotechar='"', strict=True), start=1)
                if any(c.strip() for c in row)]
        except csv.Error:
            raise RegraNegocioError("Arquivo mal formado.") from None
        if not linhas:
            raise RegraNegocioError("Arquivo vazio.")
        cabecalho = [_norm(c) for c in linhas[0][1]]
        conhecidas = set(self.OBRIGATORIAS) | set(self.OPCIONAIS)
        desconhecidas = [c for c in cabecalho if c not in conhecidas]
        faltando = [c for c in self.OBRIGATORIAS if c not in cabecalho]
        if desconhecidas or faltando or len(set(cabecalho)) != len(cabecalho):
            raise RegraNegocioError(
                "Cabeçalho inválido: use " + ";".join(self.OBRIGATORIAS + self.OPCIONAIS)
                + " (as cinco últimas são opcionais).")
        saida = []
        for numero, row in linhas[1:]:
            campos = {cabecalho[i]: (row[i].strip() if i < len(row) else "")
                      for i in range(len(cabecalho))}
            linha = LinhaPosicao(
                cod_banco=campos.get("banco"), num_agencia=campos.get("agencia"),
                num_conta=campos.get("conta"), cod_fonte=campos.get("fonte"),
                cod_unidade_gestora=campos.get("unidade_gestora"),
                sgl_unidade_gestora=campos.get("sigla_unidade_gestora"),
                nom_conta=campos.get("nome_conta"), nom_fonte=campos.get("nome_fonte"),
                numero=numero)
            for coluna, destino, rotulo in (("conta_corrente", "val_conta_corrente", "Conta corrente"),
                                            ("aplicacao", "val_aplicacao", "Aplicação"),
                                            ("total", "val_total", "Total")):
                bruto = campos.get(coluna) or ""
                if not bruto:
                    continue  # ausente: o serviço exige cc/aplicação e calcula o total
                try:
                    setattr(linha, destino, numero_br(bruto))
                except RegraNegocioError as exc:
                    linha.erro_previo = linha.erro_previo or f"{rotulo}: {exc}"
            saida.append(linha)
        return saida

    def parse_validar(self, content: bytes, filename: str, contexto: dict | None = None) -> Preview:
        import base64

        from .posicao_contabil_service import previa_dia

        contexto = contexto if contexto is not None else {}
        data = date.fromisoformat(contexto["data"])
        linhas = self._ler(content)
        resultado = previa_dia(data, data.year, linhas)
        erros = {e["linha"]: e["mensagem"] for e in resultado.detalhe_erros}
        contexto["conteudo"] = base64.b64encode(content).decode("ascii")
        contexto["posicao"] = {
            "incluir": resultado.incluidos, "atualizar": resultado.atualizados,
            "reativar": resultado.reativados, "inativar": resultado.inativados,
            "com_erro": resultado.com_erro,
            "chaves_a_inativar": resultado.chaves_a_inativar[:50],
        }
        preview = []
        for linha in linhas:
            exibe = {"Linha": linha.numero, "Banco": linha.cod_banco, "Agência": linha.num_agencia,
                     "Conta": linha.num_conta, "Fonte": linha.cod_fonte,
                     "UG": linha.cod_unidade_gestora,
                     "Conta corrente": "" if linha.val_conta_corrente is None else str(linha.val_conta_corrente),
                     "Aplicação": "" if linha.val_aplicacao is None else str(linha.val_aplicacao),
                     "Total": "" if linha.val_total is None else str(linha.val_total),
                     "Ação": resultado.acoes_por_linha.get(linha.numero, "")}
            erro = erros.get(linha.numero)
            preview.append(LinhaPreview(linha.numero, "erro" if erro else "ok", erro,
                                        {"_exibe": exibe}))
        return Preview(tipo=self.tipo, arquivo=filename, colunas=self.COLUNAS, linhas=preview)

    def gravar(self, linhas_graváveis, contexto: dict | None = None):
        import base64

        from .posicao_contabil_service import importar_dia

        from sqlalchemy.exc import IntegrityError

        from ..models.base import db
        from .posicao_contabil_service import previa_dia
        from .validacao import RegraNegocioError

        contexto = contexto or {}
        data = date.fromisoformat(contexto["data"])
        linhas = self._ler(base64.b64decode(contexto["conteudo"]))
        if previa_dia(data, data.year, linhas).gravados == 0:
            # sem linha válida não se inativa nada (a prévia desabilita o botão;
            # o servidor recusa o POST direto)
            raise RegraNegocioError("Nenhuma linha válida para importar: corrija o arquivo e envie de novo.")
        try:
            resultado = importar_dia(data, data.year, linhas)
        except IntegrityError:
            db.session.rollback()
            raise RegraNegocioError("Outra carga gravou a posição deste dia ao mesmo tempo: "
                                    "confirme a importação de novo.") from None
        return {
            "sucesso": resultado.gravados,
            "inativados": resultado.inativados,
            "chaves_inativadas": resultado.chaves_a_inativar,
            "erros": [f"linha {e['linha']} ({e['chave']}): {e['mensagem']}"
                      for e in resultado.detalhe_erros],
        }


registrar_adapter("posicao_contabil", _AdapterPosicaoContabil())
