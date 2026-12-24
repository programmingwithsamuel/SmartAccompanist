"""Settings manager with persistence and validation."""
import json
import logging
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class Settings:
    """Application settings with file persistence."""
    
    DEFAULT_SETTINGS = {
        "audio": {
            "device_index": None,
            "sample_rate": 48000,
            "block_size": 0,
            "master_volume": 1.0,
            "chord_volume": 1.0,
            "bass_volume": 1.0,
        },
        "music": {
            "key": "C",
            "mode": "Major",
            "genre": "Auto",
        },
        "ui": {
            "window_width": 1280,
            "window_height": 820,
            "theme": "dark",
            "show_advanced": False,
            "visualization_enabled": True,
        },
        "performance": {
            "analysis_quality": "balanced",  # fast, balanced, quality
            "enable_multipitch": True,
            "enable_key_estimation": True,
            "enable_tempo_estimation": True,
        },
    }
    
    def __init__(self, config_path: Optional[Path] = None):
        """Initialize settings manager.
        
        Args:
            config_path: Path to config file (default: ~/.smartaccompanist/config.json)
        """
        if config_path is None:
            config_path = Path.home() / ".smartaccompanist" / "config.json"
        
        self.config_path = Path(config_path)
        self._settings = self._load()
        self._sanitize()

    def _sanitize(self) -> None:
        """Clamp numeric and enum settings to safe ranges."""
        audio = self._settings.setdefault("audio", {})
        for vol_key in ("master_volume", "chord_volume", "bass_volume"):
            try:
                val = float(audio.get(vol_key, 1.0))
            except (TypeError, ValueError):
                val = 1.0
            audio[vol_key] = max(0.0, min(1.5, val))

        ui = self._settings.setdefault("ui", {})
        try:
            ui["window_width"] = max(1000, int(ui.get("window_width", 1280)))
        except (TypeError, ValueError):
            ui["window_width"] = 1280
        try:
            ui["window_height"] = max(700, int(ui.get("window_height", 820)))
        except (TypeError, ValueError):
            ui["window_height"] = 820

        perf = self._settings.setdefault("performance", {})
        if perf.get("analysis_quality") not in ("fast", "balanced", "quality"):
            perf["analysis_quality"] = "balanced"
    
    def _load(self) -> Dict[str, Any]:
        """Load settings from file."""
        if not self.config_path.exists():
            logger.info("No config file found, using defaults")
            return self._deep_copy(self.DEFAULT_SETTINGS)
        
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
            
            # Merge with defaults (in case new settings were added)
            settings = self._deep_copy(self.DEFAULT_SETTINGS)
            self._deep_update(settings, loaded)
            
            logger.info(f"Loaded settings from {self.config_path}")
            return settings
            
        except Exception as exc:
            logger.error(f"Failed to load settings: {exc}")
            return self._deep_copy(self.DEFAULT_SETTINGS)
    
    def save(self) -> bool:
        """Save settings to file.
        
        Returns:
            True if saved successfully
        """
        try:
            # Ensure directory exists
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            
            # Write with pretty formatting
            with open(self.config_path, 'w', encoding='utf-8') as f:
                json.dump(self._settings, f, indent=2)
            
            logger.info(f"Saved settings to {self.config_path}")
            return True
            
        except Exception as exc:
            logger.error(f"Failed to save settings: {exc}")
            return False
    
    def get(self, key: str, default: Any = None) -> Any:
        """Get setting value using dot notation.
        
        Args:
            key: Setting key (e.g., 'audio.device_index')
            default: Default value if not found
        
        Returns:
            Setting value
        """
        parts = key.split('.')
        value = self._settings
        
        for part in parts:
            if isinstance(value, dict) and part in value:
                value = value[part]
            else:
                return default
        
        return value
    
    def set(self, key: str, value: Any) -> None:
        """Set setting value using dot notation.
        
        Args:
            key: Setting key (e.g., 'audio.device_index')
            value: New value
        """
        parts = key.split('.')
        target = self._settings
        
        # Navigate to parent
        for part in parts[:-1]:
            if part not in target:
                target[part] = {}
            target = target[part]
        
        # Set value
        target[parts[-1]] = value
    
    def reset(self) -> None:
        """Reset all settings to defaults."""
        self._settings = self._deep_copy(self.DEFAULT_SETTINGS)
    
    def reset_category(self, category: str) -> None:
        """Reset a category to defaults.
        
        Args:
            category: Category name (e.g., 'audio')
        """
        if category in self.DEFAULT_SETTINGS:
            self._settings[category] = self._deep_copy(
                self.DEFAULT_SETTINGS[category]
            )
    
    @staticmethod
    def _deep_copy(obj: Any) -> Any:
        """Deep copy a dictionary."""
        if isinstance(obj, dict):
            return {k: Settings._deep_copy(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [Settings._deep_copy(item) for item in obj]
        else:
            return obj
    
    @staticmethod
    def _deep_update(target: Dict, source: Dict) -> None:
        """Deep update target dict with source dict."""
        for key, value in source.items():
            if key in target and isinstance(target[key], dict) and isinstance(value, dict):
                Settings._deep_update(target[key], value)
            else:
                target[key] = value


# Global settings instance
_settings_instance: Optional[Settings] = None


def get_settings() -> Settings:
    """Get global settings instance."""
    global _settings_instance
    if _settings_instance is None:
        _settings_instance = Settings()
    return _settings_instance
