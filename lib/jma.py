if __package__:
    from .jma_nowc import JMA_NOWC
    from .jma_radar import JMA_Radar
    from .jma_srf import JMA_SRF
    from .jma_srf15h import JMA_SRF15H
    from .jma_srfanal import JMA_SRFANAL
else:
    from jma_nowc import JMA_NOWC
    from jma_radar import JMA_Radar
    from jma_srf import JMA_SRF
    from jma_srf15h import JMA_SRF15H
    from jma_srfanal import JMA_SRFANAL

__all__ = ["JMA_NOWC", "JMA_Radar", "JMA_SRF", "JMA_SRF15H", "JMA_SRFANAL"]
