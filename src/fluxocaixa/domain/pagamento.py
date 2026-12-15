from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class PagamentoCreate(BaseModel):
    dat_pagamento: date
    cod_orgao: int
    seq_qualificador: int | None = None
    val_pagamento: Decimal
    dsc_pagamento: str | None = None
    cod_documento_origem: str | None = None   # desembolso R58 (CH-46b1)

class PagamentoOut(PagamentoCreate):
    seq_pagamento: int
