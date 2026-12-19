"""RustFS service configuration."""
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class RustfsSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    RUSTFS_IMAGE: str = Field(
        default="rustfs/rustfs:1.0.7",
        alias="COMPASSX_RUSTFS_IMAGE",
    )
    RUSTFS_NAMESPACE: str = Field(default="compassx-jobs", alias="COMPASSX_RUSTFS_NAMESPACE")
    RUSTFS_DEPLOYMENT_NAME: str = Field(default="compassx-rustfs", alias="COMPASSX_RUSTFS_DEPLOYMENT_NAME")
    RUSTFS_SERVICE_NAME: str = Field(default="rustfs", alias="COMPASSX_RUSTFS_SERVICE_NAME")
    RUSTFS_CONSOLE_SERVICE_NAME: str = Field(
        default="rustfs-console",
        alias="COMPASSX_RUSTFS_CONSOLE_SERVICE_NAME",
    )
    RUSTFS_PORT: int = Field(default=9000, alias="COMPASSX_RUSTFS_PORT")
    RUSTFS_CONSOLE_PORT: int = Field(default=9001, alias="COMPASSX_RUSTFS_CONSOLE_PORT")
    RUSTFS_CONSOLE_SERVICE_TYPE: str = Field(
        default="LoadBalancer",
        alias="COMPASSX_RUSTFS_CONSOLE_SERVICE_TYPE",
    )
    RUSTFS_CONSOLE_NODE_PORT: int | None = Field(
        default=None,
        alias="COMPASSX_RUSTFS_CONSOLE_NODE_PORT",
    )
    RUSTFS_CONSOLE_LOAD_BALANCER_IP: str = Field(
        default="",
        alias="COMPASSX_RUSTFS_CONSOLE_LOAD_BALANCER_IP",
    )
    RUSTFS_CONSOLE_EXTERNAL_URL: str = Field(
        default="",
        alias="COMPASSX_RUSTFS_CONSOLE_EXTERNAL_URL",
    )
    RUSTFS_LOCAL_ACCESS_MODE: str = Field(
        default="port-forward",
        alias="COMPASSX_RUSTFS_LOCAL_ACCESS_MODE",
    )
    RUSTFS_ROOT_USER: str = Field(default="rustfsadmin", alias="COMPASSX_RUSTFS_ROOT_USER")
    RUSTFS_ROOT_PASSWORD: str = Field(default="rustfsadmin", alias="COMPASSX_RUSTFS_ROOT_PASSWORD")
    RUSTFS_PVC_NAME: str = Field(default="compassx-rustfs-data", alias="COMPASSX_RUSTFS_PVC_NAME")
    RUSTFS_STORAGE_SIZE: str = Field(default="10Gi", alias="COMPASSX_RUSTFS_STORAGE_SIZE")


rustfs_settings = RustfsSettings()
