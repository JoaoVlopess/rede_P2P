from p2p.metrics import EventType


def sends(result):
    """(tipo, remetente, destinatário, ttl) de cada envio, em ordem."""
    return [
        ("QUERY" if e.type == EventType.QUERY_SENT else "RESPONSE", e.sender_id, e.recipient_id, e.ttl)
        for e in result.events
        if e.type in (EventType.QUERY_SENT, EventType.RESPONSE_SENT)
    ]


class ScriptedRng:
    """Substitui `random.Random` com sorteios predeterminados.

    Falha se o roteiro pedir um vizinho fora da lista oferecida ou acabar antes
    da busca. Guarda as listas recebidas para verificar a ordem dos vizinhos.
    """

    def __init__(self, picks):
        self.picks = list(picks)
        self.offered = []

    def choice(self, seq):
        self.offered.append(tuple(seq))
        assert self.picks, f"roteiro esgotado; opções eram {seq}"
        pick = self.picks.pop(0)
        assert pick in seq, f"{pick!r} não está entre {seq}"
        return pick
