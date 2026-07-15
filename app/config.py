import os
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")
    
    # Database
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL", 
        "postgresql://ranger_admin:grid_password_99@localhost:5432/morphin_grid"
    )
    
    # Cache / Message Broker
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    CELERY_BROKER_URL: str = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
    CELERY_RESULT_BACKEND: str = os.getenv("CELERY_RESULT_BACKEND", "redis://localhost:6379/0")
    
    # ML Pipeline Settings
    MODEL_PATH: str = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 
        "app", "ml", "model.joblib"
    )
    
    # Signal processing & windowing configurations
    SAMPLING_RATE_HZ: float = 50.0  # 50 readings per second
    WINDOW_SIZE_SECONDS: float = 2.56
    WINDOW_OVERLAP_FRACTION: float = 0.5  # 50% overlap
    
    @property
    def window_size_samples(self) -> int:
        return int(self.SAMPLING_RATE_HZ * self.WINDOW_SIZE_SECONDS)  # 50 * 2.56 = 128
        
    @property
    def window_overlap_samples(self) -> int:
        return int(self.window_size_samples * self.WINDOW_OVERLAP_FRACTION)  # 64
        
    # Wellness Alerts Configuration
    WELLNESS_LAYING_WINDOW_COUNT: int = 5  # Flag if laying down for 5 consecutive windows
    WELLNESS_CONFIDENCE_THRESHOLD: float = 0.70  # Only count windows with high classification confidence

    model_config = SettingsConfigDict(case_sensitive=True)

settings = Settings()
