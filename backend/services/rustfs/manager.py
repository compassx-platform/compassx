"""RustFS service manager."""
import logging

from kubernetes import client
from kubernetes.client.exceptions import ApiException

from compute.config import compute_settings
from compute.k8s_client import get_k8s_client
from services.base import BaseServiceManager, ServicePhase, ServiceResourceUsage, ServiceStatus
from services.enterprise_gateway.config import eg_settings
from services.rustfs.config import rustfs_settings
from services.rustfs.manifests import (
    bucket_names,
    build_rustfs_console_service,
    build_rustfs_deployment,
    build_rustfs_pvc,
    build_rustfs_service,
)
from services.storage.config import storage_settings
from services.storage.fs import RustFSClient

logger = logging.getLogger(__name__)


class RustFSManager(BaseServiceManager):
    def _ensure_namespace(self, namespace: str) -> None:
        core = get_k8s_client().core()
        try:
            core.read_namespace(name=namespace)
        except ApiException as exc:
            if exc.status == 404:
                core.create_namespace(
                    body=client.V1Namespace(
                        metadata=client.V1ObjectMeta(
                            name=namespace,
                            labels={"compassx/managed": "true"},
                        )
                    )
                )
            else:
                raise

    def start(self) -> ServiceStatus:
        namespace = rustfs_settings.RUSTFS_NAMESPACE
        self._ensure_namespace(namespace)
        core = get_k8s_client().core()
        apps = get_k8s_client().apps()

        pvc = build_rustfs_pvc(namespace)
        try:
            core.read_namespaced_persistent_volume_claim(
                name=rustfs_settings.RUSTFS_PVC_NAME,
                namespace=namespace,
            )
        except ApiException as exc:
            if exc.status == 404:
                core.create_namespaced_persistent_volume_claim(namespace=namespace, body=pvc)
            else:
                raise

        self._retire_legacy(namespace)
        deployment = build_rustfs_deployment(namespace)
        try:
            apps.replace_namespaced_deployment(
                name=rustfs_settings.RUSTFS_DEPLOYMENT_NAME,
                namespace=namespace,
                body=deployment,
            )
        except ApiException as exc:
            if exc.status == 404:
                apps.create_namespaced_deployment(namespace=namespace, body=deployment)
            else:
                raise

        for svc in [build_rustfs_service(namespace), build_rustfs_console_service(namespace)]:
            try:
                core.replace_namespaced_service(
                    name=svc.metadata.name,
                    namespace=namespace,
                    body=svc,
                )
            except ApiException as exc:
                if exc.status == 404:
                    core.create_namespaced_service(namespace=namespace, body=svc)
                else:
                    raise

        return ServiceStatus(phase=ServicePhase.STARTING, message="RustFS starting.", details=self._details())

    def stop(self) -> ServiceStatus:
        namespace = rustfs_settings.RUSTFS_NAMESPACE
        core = get_k8s_client().core()
        apps = get_k8s_client().apps()
        for delete_fn, name in [
            (apps.delete_namespaced_deployment, rustfs_settings.RUSTFS_DEPLOYMENT_NAME),
            (core.delete_namespaced_service, rustfs_settings.RUSTFS_SERVICE_NAME),
            (core.delete_namespaced_service, rustfs_settings.RUSTFS_CONSOLE_SERVICE_NAME),
        ]:
            try:
                delete_fn(name=name, namespace=namespace)
            except ApiException as exc:
                if exc.status != 404:
                    raise
        return ServiceStatus(phase=ServicePhase.STOPPED, message="RustFS stopped.", details=self._details())

    def restart(self) -> ServiceStatus:
        return self.start()

    def get_status(self) -> ServiceStatus:
        apps = get_k8s_client().apps()
        namespace = rustfs_settings.RUSTFS_NAMESPACE
        try:
            deploy = apps.read_namespaced_deployment(
                name=rustfs_settings.RUSTFS_DEPLOYMENT_NAME,
                namespace=namespace,
            )
            available = deploy.status.available_replicas or 0
            phase = ServicePhase.RUNNING if available >= 1 else ServicePhase.STARTING
            msg = "RustFS running." if available >= 1 else "RustFS starting."
            return ServiceStatus(phase=phase, message=msg, details=self._details())
        except ApiException as exc:
            if exc.status == 404:
                return ServiceStatus(phase=ServicePhase.STOPPED, message="RustFS not deployed.", details=self._details())
            raise

    def get_resource_usage(self) -> ServiceResourceUsage:
        return ServiceResourceUsage(metrics_available=False)

    def ensure_buckets(self) -> None:
        fs = RustFSClient()
        for bucket in bucket_names():
            fs.ensure_bucket(bucket)
        logger.info("rustfs: buckets ready: %s", ", ".join(bucket_names()))

    def _retire_legacy(self, namespace: str) -> None:
        """Remove a previously deployed RustFS server when the names have changed."""
        current = {
            rustfs_settings.RUSTFS_DEPLOYMENT_NAME,
            rustfs_settings.RUSTFS_SERVICE_NAME,
            rustfs_settings.RUSTFS_CONSOLE_SERVICE_NAME,
        }
        core = get_k8s_client().core()
        apps = get_k8s_client().apps()
        legacy = (
            (apps.delete_namespaced_deployment, "compassx-minio"),
            (apps.delete_namespaced_deployment, "compassx-seaweedfs"),
            (core.delete_namespaced_service, "minio"),
            (core.delete_namespaced_service, "minio-console"),
            (core.delete_namespaced_service, "seaweedfs"),
            (core.delete_namespaced_service, "seaweedfs-console"),
        )
        for delete_fn, name in legacy:
            if name in current:
                continue
            try:
                delete_fn(name=name, namespace=namespace)
            except ApiException as exc:
                if exc.status != 404:
                    logger.warning("rustfs: could not remove legacy %s: %s", name, exc.status)

    def _details(self) -> dict:
        external_ui_url = rustfs_settings.RUSTFS_CONSOLE_EXTERNAL_URL.strip()
        return {
            "namespace": rustfs_settings.RUSTFS_NAMESPACE,
            "service_name": rustfs_settings.RUSTFS_SERVICE_NAME,
            "console_service_name": rustfs_settings.RUSTFS_CONSOLE_SERVICE_NAME,
            "endpoint": storage_settings.rustfs_endpoint_for_app(),
            "ui_url": (
                f"http://localhost:{rustfs_settings.RUSTFS_CONSOLE_PORT}"
                if compute_settings.is_local()
                else (
                    external_ui_url
                    or f"http://{rustfs_settings.RUSTFS_CONSOLE_SERVICE_NAME}.{eg_settings.EG_NAMESPACE}.svc.cluster.local:{rustfs_settings.RUSTFS_CONSOLE_PORT}"
                )
            ),
            "dags_bucket": storage_settings.STORAGE_DAGS_BUCKET,
            "outputs_bucket": storage_settings.STORAGE_OUTPUTS_BUCKET,
        }


_rustfs_manager: RustFSManager | None = None


def get_rustfs_manager() -> RustFSManager:
    global _rustfs_manager
    if _rustfs_manager is None:
        _rustfs_manager = RustFSManager()
    return _rustfs_manager
