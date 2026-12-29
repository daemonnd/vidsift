from vidsift.features.service.base import VidsiftService


class LaunchdService(VidsiftService):
    def install_service(self) -> None:
        pass

    def uninstall_service(self) -> None:
        pass

    def start_service(self) -> None:
        pass

    def stop_service(self) -> None:
        pass

    def restart_service(self) -> None:
        pass

    def get_status(self) -> str | None:
        pass
