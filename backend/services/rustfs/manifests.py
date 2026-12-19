"""K8s manifests for the RustFS S3 service."""
import os

from kubernetes import client

from services.rustfs.config import rustfs_settings
from services.storage.config import storage_settings


def build_rustfs_pvc(namespace: str) -> client.V1PersistentVolumeClaim:
    return client.V1PersistentVolumeClaim(
        api_version="v1",
        kind="PersistentVolumeClaim",
        metadata=client.V1ObjectMeta(name=rustfs_settings.RUSTFS_PVC_NAME, namespace=namespace),
        spec=client.V1PersistentVolumeClaimSpec(
            access_modes=["ReadWriteOnce"],
            resources=client.V1VolumeResourceRequirements(
                requests={"storage": rustfs_settings.RUSTFS_STORAGE_SIZE}
            ),
        ),
    )


def build_rustfs_deployment(namespace: str) -> client.V1Deployment:
    labels = {
        "app": "compassx",
        "compassx/service": "rustfs",
        "app.kubernetes.io/component": "rustfs",
    }
    probe = client.V1Probe(
        http_get=client.V1HTTPGetAction(path="/health/ready", port="api"),
        initial_delay_seconds=10,
        period_seconds=10,
        timeout_seconds=3,
        failure_threshold=6,
    )
    return client.V1Deployment(
        api_version="apps/v1",
        kind="Deployment",
        metadata=client.V1ObjectMeta(
            name=rustfs_settings.RUSTFS_DEPLOYMENT_NAME,
            namespace=namespace,
            labels=labels,
        ),
        spec=client.V1DeploymentSpec(
            replicas=1,
            selector=client.V1LabelSelector(match_labels=labels),
            template=client.V1PodTemplateSpec(
                metadata=client.V1ObjectMeta(labels=labels),
                spec=client.V1PodSpec(
                    security_context=client.V1PodSecurityContext(
                        run_as_non_root=True,
                        run_as_user=10001,
                        run_as_group=10001,
                        fs_group=10001,
                    ),
                    containers=[
                        client.V1Container(
                            name="rustfs",
                            image=rustfs_settings.RUSTFS_IMAGE,
                            args=["/data"],
                            security_context=client.V1SecurityContext(
                                run_as_non_root=True,
                                run_as_user=10001,
                                run_as_group=10001,
                            ),
                            env=[
                                client.V1EnvVar(name="RUSTFS_VOLUMES", value="/data"),
                                client.V1EnvVar(name="RUSTFS_ADDRESS", value="0.0.0.0:9000"),
                                client.V1EnvVar(name="RUSTFS_CONSOLE_ADDRESS", value="0.0.0.0:9001"),
                                client.V1EnvVar(name="RUSTFS_CONSOLE_ENABLE", value="true"),
                                client.V1EnvVar(name="RUSTFS_OBS_LOGGER_LEVEL", value="info"),
                                client.V1EnvVar(name="RUSTFS_OBS_LOG_DIRECTORY", value="/tmp/rustfs-logs"),
                                client.V1EnvVar(
                                    name="RUSTFS_ACCESS_KEY",
                                    value=rustfs_settings.RUSTFS_ROOT_USER,
                                ),
                                client.V1EnvVar(
                                    name="RUSTFS_SECRET_KEY",
                                    value=rustfs_settings.RUSTFS_ROOT_PASSWORD,
                                ),
                            ],
                            ports=[
                                client.V1ContainerPort(container_port=rustfs_settings.RUSTFS_PORT, name="api"),
                                client.V1ContainerPort(container_port=rustfs_settings.RUSTFS_CONSOLE_PORT, name="console"),
                            ],
                            liveness_probe=probe,
                            readiness_probe=probe,
                            volume_mounts=[client.V1VolumeMount(name="rustfs-data", mount_path="/data")],
                            resources=client.V1ResourceRequirements(
                                requests={"cpu": "250m", "memory": "512Mi"},
                                limits={"cpu": "1", "memory": "1Gi"},
                            ),
                        )
                    ],
                    volumes=[
                        client.V1Volume(
                            name="rustfs-data",
                            persistent_volume_claim=client.V1PersistentVolumeClaimVolumeSource(
                                claim_name=rustfs_settings.RUSTFS_PVC_NAME
                            ),
                        )
                    ],
                ),
            ),
        ),
    )


def build_rustfs_service(namespace: str) -> client.V1Service:
    return client.V1Service(
        api_version="v1",
        kind="Service",
        metadata=client.V1ObjectMeta(
            name=rustfs_settings.RUSTFS_SERVICE_NAME,
            namespace=namespace,
            labels={"app": "compassx", "compassx/service": "rustfs"},
        ),
        spec=client.V1ServiceSpec(
            selector={"app": "compassx", "compassx/service": "rustfs", "app.kubernetes.io/component": "rustfs"},
            ports=[client.V1ServicePort(name="api", port=rustfs_settings.RUSTFS_PORT, target_port=rustfs_settings.RUSTFS_PORT)],
        ),
    )


def build_rustfs_console_service(namespace: str) -> client.V1Service:
    service_type = rustfs_settings.RUSTFS_CONSOLE_SERVICE_TYPE or "ClusterIP"
    service_port = client.V1ServicePort(
        name="console",
        port=rustfs_settings.RUSTFS_CONSOLE_PORT,
        target_port=rustfs_settings.RUSTFS_CONSOLE_PORT,
    )
    if rustfs_settings.RUSTFS_CONSOLE_NODE_PORT:
        service_port.node_port = rustfs_settings.RUSTFS_CONSOLE_NODE_PORT

    spec = client.V1ServiceSpec(
        type=service_type,
        selector={"app": "compassx", "compassx/service": "rustfs", "app.kubernetes.io/component": "rustfs"},
        ports=[service_port],
    )
    if rustfs_settings.RUSTFS_CONSOLE_LOAD_BALANCER_IP:
        spec.load_balancer_ip = rustfs_settings.RUSTFS_CONSOLE_LOAD_BALANCER_IP

    return client.V1Service(
        api_version="v1",
        kind="Service",
        metadata=client.V1ObjectMeta(
            name=rustfs_settings.RUSTFS_CONSOLE_SERVICE_NAME,
            namespace=namespace,
            labels={"app": "compassx", "compassx/service": "rustfs-console"},
        ),
        spec=spec,
    )


def bucket_names() -> list[str]:
    names = [
        os.environ.get("STORAGE_BUCKET", "compassx") or "compassx",
        storage_settings.STORAGE_DAGS_BUCKET,
        storage_settings.STORAGE_OUTPUTS_BUCKET,
        storage_settings.STORAGE_NOTEBOOKS_BUCKET,
        "mlflow-artifacts",
    ]
    unique: list[str] = []
    for name in names:
        if name and name not in unique:
            unique.append(name)
    return unique
