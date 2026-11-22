// Конфиг реактора из редактора (кнопка «Копировать конфиг»). null — цвета по умолчанию из reactor.js.
window.REACTOR_CONFIG = {
  "dark": "#141a33",
  "fade": 0.7,
  "states": {
    "IDLE": {
      "main": "#4361ee", "accent": "#7cc8ff", "core": "#e6ecff", "glow": "#4361ee",
      "glowSize": 24, "spin": 22, "pulse": 1.8, "pulseScale": 1.06, "fx": []
    },
    "WAKE": {
      "main": "#FFFFFF", "accent": "#CFFFFF", "core": "#FFFFFF", "glow": "#FFFFFF",
      "glowSize": 44, "spin": 9.5, "pulse": 0.8, "pulseScale": 1.12, "fx": ["ripple", "breathe"]
    },
    "LISTENING": {
      "main": "#00FFAA", "accent": "#9CFFD8", "core": "#E6FFF5", "glow": "#00FFAA",
      "glowSize": 40, "spin": 12, "pulse": 0.9, "pulseScale": 1.1, "fx": ["ripple", "breathe", "sparks"]
    },
    "THINKING": {
      "main": "#a78bfa", "accent": "#d4c4ff", "core": "#f1ebff", "glow": "#a78bfa",
      "glowSize": 36, "spin": 7, "pulse": 1.2, "pulseScale": 1.05, "fx": ["radar", "orbit"]
    },
    "SPEAKING": {
      "main": "#e6ecff", "accent": "#9fb2ff", "core": "#ffffff", "glow": "#4361ee",
      "glowSize": 50, "spin": 11.5, "pulse": 0.5, "pulseScale": 1.08, "fx": ["eq", "breathe", "sparks"]
    },
    "ERROR": {
      "main": "#FF3355", "accent": "#FF8FA2", "core": "#FFE0E6", "glow": "#FF3355",
      "glowSize": 40, "spin": 30, "pulse": 1.4, "pulseScale": 1.04, "fx": ["flicker", "sparks"]
    }
  }
};
