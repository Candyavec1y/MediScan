"""Acquisition en direct : flux vidéo, QR codes des pales, Arduino (vrais ou simulés)."""
import config


def creer_banc():
    """Renvoie (flux, arduino) selon config.SOURCE."""
    if config.SOURCE == "simulation":
        from .simulation import ArduinoSimulation, BancSimule, FluxSimulation

        banc = BancSimule()
        return FluxSimulation(banc), ArduinoSimulation(banc)
    from .arduino import creer_arduino
    from .flux import FluxVideo

    return FluxVideo(config.FLUX_URL), creer_arduino()
