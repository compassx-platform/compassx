"""K8s manifests for the SeaweedFS S3 service."""
import os

from kubernetes import client

from services.minio.config import minio_settings
from services.storage.config import storage_settings

_SEAWEED_START = r"""
umask 077
ak=$(printf '%s' "$MINIO_ROOT_USER" | sed 's/\\/\\\\/g; s/"/\\"/g')
sk=$(printf '%s' "$MINIO_ROOT_PASSWORD" | sed 's/\\/\\\\/g; s/"/\\"/g')
printf '%s\n' "{\"identities\":[{\"name\":\"compassx\",\"credentials\":[{\"accessKey\":\"${ak}\",\"secretKey\":\"${sk}\"}],\"actions\":[\"Admin\",\"Read\",\"List\",\"Tagging\",\"Write\"]}]}" > /tmp/s3.json
exec /usr/bin/weed -logtostderr=true server -dir=/data -volume.max=0 -master.volumeSizeLimitMB=1024 -s3 -s3.port=9000 -s3.config=/tmp/s3.json -metricsPort=9324
""".strip()


def build_minio_pvc(namespace: str) -> client.V1PersistentVolumeClaim:
    return client.V1PersistentVolumeClaim(
        api_version="v1",
        kind="PersistentVolumeClaim",
        metadata=client.V1ObjectMeta(name=minio_settings.MINIO_PVC_NAME, namespace=namespace),
        spec=client.V1PersistentVolumeClaimSpec(
            access_modes=["ReadWriteOnce"],
            resources=client.V1VolumeResourceRequirements(
                requests={"storage": minio_settings.MINIO_STORAGE_SIZE}
            ),
        ),
    )


def build_minio_deployment(namespace: str) -> client.V1Deployment:
    labels = {
        "app": "compassx",
        "compassx/service": "minio",
        "app.kubernetes.io/component": "seaweedfs",
    }
    probe = client.V1Probe(
        http_get=client.V1HTTPGetAction(path="/cluster/status", port=9333),
        initial_delay_seconds=10,
        period_seconds=10,
        timeout_seconds=3,
        failure_threshold=6,
    )
    return client.V1Deployment(
        api_version="apps/v1",
        kind="Deployment",
        metadata=client.V1ObjectMeta(
            name=minio_settings.MINIO_DEPLOYMENT_NAME,
            namespace=namespace,
            labels=labels,
        ),
        spec=client.V1DeploymentSpec(
            replicas=1,
            selector=client.V1LabelSelector(match_labels=labels),
            template=client.V1PodTemplateSpec(
                metadata=client.V1ObjectMeta(labels=labels),
                spec=client.V1PodSpec(
                    containers=[
                        client.V1Container(
                            name="seaweedfs",
                            image=minio_settings.MINIO_IMAGE,
                            command=["/bin/sh", "-ec", _SEAWEED_START],
                            env=[
                                client.V1EnvVar(
                                    name="MINIO_ROOT_USER",
                                    value=minio_settings.MINIO_ROOT_USER,
                                ),
                                client.V1EnvVar(
                                    name="MINIO_ROOT_PASSWORD",
                                    value=minio_settings.MINIO_ROOT_PASSWORD,
                                ),
                            ],
                            ports=[
                                client.V1ContainerPort(container_port=minio_settings.MINIO_PORT, name="api"),
                                client.V1ContainerPort(container_port=8888, name="filer"),
                                client.V1ContainerPort(container_port=9333, name="master"),
                                client.V1ContainerPort(container_port=9324, name="metrics"),
                            ],
                            liveness_probe=probe,
                            readiness_probe=probe,
                            volume_mounts=[client.V1VolumeMount(name="minio-data", mount_path="/data")],
                            resources=client.V1ResourceRequirements(
                                requests={"cpu": "250m", "memory": "512Mi"},
                                limits={"cpu": "1", "memory": "1Gi"},
                            ),
                        )
                    ],
                    volumes=[
                        client.V1Volume(
                            name="minio-data",
                            persistent_volume_claim=client.V1PersistentVolumeClaimVolumeSource(
                                claim_name=minio_settings.MINIO_PVC_NAME
                            ),
                        )
                    ],
                ),
            ),
        ),
    )


def build_minio_service(namespace: str) -> client.V1Service:
    return client.V1Service(
        api_version="v1",
        kind="Service",
        metadata=client.V1ObjectMeta(
            name=minio_settings.MINIO_SERVICE_NAME,
            namespace=namespace,
            labels={"app": "compassx", "compassx/service": "minio"},
        ),
        spec=client.V1ServiceSpec(
            selector={"app": "compassx", "compassx/service": "minio", "app.kubernetes.io/component": "seaweedfs"},
            ports=[client.V1ServicePort(name="api", port=minio_settings.MINIO_PORT, target_port=minio_settings.MINIO_PORT)],
        ),
    )


def build_minio_console_service(namespace: str) -> client.V1Service:
    service_type = minio_settings.MINIO_CONSOLE_SERVICE_TYPE or "ClusterIP"
    service_port = client.V1ServicePort(
        name="console",
        port=minio_settings.MINIO_CONSOLE_PORT,
        target_port=8888,
    )
    if minio_settings.MINIO_CONSOLE_NODE_PORT:
        service_port.node_port = minio_settings.MINIO_CONSOLE_NODE_PORT

    spec = client.V1ServiceSpec(
        type=service_type,
        selector={"app": "compassx", "compassx/service": "minio", "app.kubernetes.io/component": "seaweedfs"},
        ports=[service_port],
    )
    if minio_settings.MINIO_CONSOLE_LOAD_BALANCER_IP:
        spec.load_balancer_ip = minio_settings.MINIO_CONSOLE_LOAD_BALANCER_IP

    return client.V1Service(
        api_version="v1",
        kind="Service",
        metadata=client.V1ObjectMeta(
            name=minio_settings.MINIO_CONSOLE_SERVICE_NAME,
            namespace=namespace,
            labels={"app": "compassx", "compassx/service": "minio-console"},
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
