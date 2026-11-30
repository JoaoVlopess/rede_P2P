"""Políticas de busca: Flooding e Random Walk (variantes informadas via opção `informed`)."""

from __future__ import annotations

from p2p.algorithms.base import SearchPolicy
from p2p.algorithms.flooding import FloodingPolicy
from p2p.algorithms.random_walk import RandomWalkPolicy
from p2p.models import Algorithm

# As variantes informadas reutilizam a mesma política de encaminhamento; a
# consulta ao cache e a aprendizagem ficam no contexto da operação.
_POLICIES: dict[Algorithm, SearchPolicy] = {
    Algorithm.FLOODING: FloodingPolicy(),
    Algorithm.INFORMED_FLOODING: FloodingPolicy(),
    Algorithm.RANDOM_WALK: RandomWalkPolicy(),
    Algorithm.INFORMED_RANDOM_WALK: RandomWalkPolicy(),
}


def get_policy(algo: Algorithm) -> SearchPolicy:
    try:
        return _POLICIES[algo]
    except KeyError:
        raise NotImplementedError(f"algoritmo {algo.value!r} ainda não implementado") from None
