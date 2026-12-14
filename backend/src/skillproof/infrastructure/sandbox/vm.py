from skillproof.application.interfaces.sandbox import Sandbox, SandboxProvider, SandboxRef, SandboxSpec
from skillproof.domain.submissions.entities import SandboxProviderKind


class VmSandboxProvider(SandboxProvider):
    """Production provider (VM pool + SSH). Out of scope of the first version (section 1)."""

    kind = SandboxProviderKind.VM

    async def create(self, spec: SandboxSpec) -> SandboxRef:
        raise NotImplementedError("VmSandboxProvider is not implemented yet")

    async def connect(self, ref: SandboxRef) -> Sandbox:
        raise NotImplementedError("VmSandboxProvider is not implemented yet")

    async def destroy(self, ref: SandboxRef) -> None:
        raise NotImplementedError("VmSandboxProvider is not implemented yet")

    async def is_alive(self, ref: SandboxRef) -> bool:
        return False
