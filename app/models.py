import uuid
from sqlalchemy import Column, String, DateTime, Float, ForeignKey, Index, text, func, UUID, JSON, Integer, Text
from sqlalchemy.orm import relationship
from app.database import Base

class Ranger(Base):
    __tablename__ = "rangers"
    
    id = Column(String(50), primary_key=True, index=True)  # e.g., red_ranger
    name = Column(String(100), nullable=False)
    color = Column(String(50), nullable=False)
    status = Column(String(50), default="active", nullable=False)  # active, injured, resting
    
    # Relationships
    zords = relationship("Zord", back_populates="ranger")
    clean_readings = relationship("CleanReading", back_populates="ranger")
    activity_windows = relationship("ActivityWindow", back_populates="ranger")


class Zord(Base):
    __tablename__ = "zords"
    
    id = Column(String(50), primary_key=True, index=True)  # e.g., tyrannosaurus
    name = Column(String(100), nullable=False)
    ranger_id = Column(String(50), ForeignKey("rangers.id"), nullable=False)
    
    # Relationships
    ranger = relationship("Ranger", back_populates="zords")


class IngestionBatch(Base):
    __tablename__ = "ingestion_batches"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source = Column(String(255), nullable=False)  # expanded to allow long filenames
    received_at = Column(DateTime, server_default=func.now(), nullable=False)
    record_count = Column(Integer, default=0, nullable=False)
    corrupted_count = Column(Integer, default=0, nullable=False)
    duplicate_count = Column(Integer, default=0, nullable=False)
    status = Column(String(50), default="pending", nullable=False)  # pending, processing, completed, failed
    error_message = Column(Text, nullable=True)  # captures task tracebacks
    
    # Relationships
    raw_readings = relationship("RawReading", back_populates="batch")


class RawReading(Base):
    __tablename__ = "raw_readings"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ranger_id = Column(String(50), nullable=False)
    zord_id = Column(String(50), nullable=True)
    sensor_type = Column(String(50), nullable=False)  # suit_telemetry, etc.
    payload_raw = Column(JSON, nullable=False)
    received_at = Column(DateTime, server_default=func.now(), nullable=False)
    ingestion_batch_id = Column(UUID(as_uuid=True), ForeignKey("ingestion_batches.id"), nullable=False)
    content_hash = Column(String(64), nullable=False, index=True)
    
    # Relationships
    batch = relationship("IngestionBatch", back_populates="raw_readings")
    clean_reading = relationship("CleanReading", foreign_keys="CleanReading.raw_reading_id", back_populates="raw_reading", uselist=False)


class CleanReading(Base):
    __tablename__ = "clean_readings"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    raw_reading_id = Column(UUID(as_uuid=True), ForeignKey("raw_readings.id"), nullable=False)
    ranger_id = Column(String(50), ForeignKey("rangers.id"), nullable=False)
    timestamp = Column(DateTime, nullable=False)
    accel_x = Column(Float, nullable=True)  # nullable because corrupted readings might miss these
    accel_y = Column(Float, nullable=True)
    accel_z = Column(Float, nullable=True)
    gyro_x = Column(Float, nullable=True)
    gyro_y = Column(Float, nullable=True)
    gyro_z = Column(Float, nullable=True)
    activity_label = Column(String(50), nullable=True)
    confidence = Column(Float, nullable=True)
    is_duplicate_of = Column(UUID(as_uuid=True), ForeignKey("raw_readings.id"), nullable=True)
    
    # Relationships
    raw_reading = relationship("RawReading", foreign_keys=[raw_reading_id], back_populates="clean_reading")
    ranger = relationship("Ranger", back_populates="clean_readings")
    duplicate_of_reading = relationship("RawReading", foreign_keys=[is_duplicate_of])

    # Composite Index: (ranger_id, timestamp) for fast time-series queries
    # Index on activity_label for filtering
    __table_args__ = (
        Index("idx_ranger_timestamp", "ranger_id", "timestamp"),
        Index("idx_activity_label", "activity_label"),
    )


class ActivityWindow(Base):
    __tablename__ = "activity_windows"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ranger_id = Column(String(50), ForeignKey("rangers.id"), nullable=False)
    window_start = Column(DateTime, nullable=False)
    window_end = Column(DateTime, nullable=False)
    activity_label = Column(String(50), nullable=False)
    confidence = Column(Float, nullable=False)
    feature_vector = Column(JSON, nullable=True)
    
    # Relationships
    ranger = relationship("Ranger", back_populates="activity_windows")
    
    __table_args__ = (
        Index("idx_window_ranger_time", "ranger_id", "window_start", "window_end"),
    )
