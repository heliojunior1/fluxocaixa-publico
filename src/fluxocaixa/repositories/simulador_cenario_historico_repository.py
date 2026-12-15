"""Repository para histórico de cenários do simulador."""

from ..models import SimuladorCenarioHistorico, db


class SimuladorCenarioHistoricoRepository:
    """Repository para operações com histórico de cenários."""
    
    def __init__(self):
        self.session = db.session
    
    def create_snapshot(self, snapshot: SimuladorCenarioHistorico) -> SimuladorCenarioHistorico:
        """Cria um novo snapshot de cenário."""
        self.session.add(snapshot)
        self.session.commit()
        return snapshot
    
    def get_snapshots_by_cenario(
        self, 
        seq_simulador_cenario: int
    ) -> list[SimuladorCenarioHistorico]:
        """Retorna todos os snapshots de um cenário, ordenados por data."""
        return (
            SimuladorCenarioHistorico.query
            .filter_by(seq_simulador_cenario=seq_simulador_cenario)
            .order_by(SimuladorCenarioHistorico.dat_snapshot.asc())
            .all()
        )
    
    def get_snapshot_by_id(self, seq_historico: int) -> SimuladorCenarioHistorico | None:
        """Retorna um snapshot específico por ID."""
        return SimuladorCenarioHistorico.query.get(seq_historico)
    
    def delete_snapshots_by_cenario(self, seq_simulador_cenario: int) -> int:
        """Deleta todos os snapshots de um cenário. Retorna quantidade deletada."""
        count = (
            SimuladorCenarioHistorico.query
            .filter_by(seq_simulador_cenario=seq_simulador_cenario)
            .delete()
        )
        self.session.commit()
        return count
