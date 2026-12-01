"""Reglas locales para priorizar riesgos ambientales e intrusiones."""

import config


class Security:
    """Evalúa peligros y decide qué actuadores deben permanecer activos."""

    def environmental_hazards(self, temperature_c, gas_raw, sensor_error=None):
        """Devuelve los riesgos ambientales que superan los umbrales."""
        hazards = []
        if sensor_error:
            hazards.append("dht_sensor_fault")
        if temperature_c is not None and temperature_c >= config.TEMPERATURE_ALERT_C:
            hazards.append("high_temperature")
        if gas_raw >= config.GAS_ALERT_THRESHOLD:
            hazards.append("gas_threshold")
        return hazards

    def should_activate_alarm(self, monitoring_enabled, movement, distance_cm, hazards):
        """Activa la alarma por riesgo ambiental o intrusión con monitoreo armado."""
        intrusion = (
            monitoring_enabled
            and (movement == 1 or (
                distance_cm is not None
                and distance_cm < config.DISTANCE_LIMIT_CM
            ))
        )
        return bool(hazards) or intrusion

    def should_run_fan(self, hazards, remote_fan):
        """Prioriza la ventilación por riesgo sobre el control manual."""
        if hazards:
            return True
        return bool(remote_fan)
