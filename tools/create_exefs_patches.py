from pathlib import Path
from typing import NamedTuple

import ips
import keystone

VERSIONS = {
    "1.0.0": "49161D9CCBC15DF944D0B6278A3C446C006B0BE8",
    "2.1.0": "646761F643AFEBB379EDD5E6A5151AF2CEF93DC1",
}
NOP = bytes.fromhex("1F2003D5")

this_folder = Path(__file__).parent
patches_source = this_folder.joinpath("exefs_sources")


class NSOPatch(ips.Patch):
    def __init__(self) -> None:
        # always use IPS32
        super().__init__(True)

    def add_record(self, offset: int, content: any, rle_size: int = -1) -> None:
        # NSO files have a 0x100 byte header which is not accounted
        # for in Ghidra/IDA but is accounted for in the IPS
        return super().add_record(offset + 0x100, content, rle_size)


class VersionedPatch(dict):
    def __missing__(self, key: str) -> any:
        return self[max(self.keys())]

    # use the highest version with a patch defined


class AsmVersion(NamedTuple):
    offset: int
    replacements: dict[str, str]


class AsmPatch:
    assembler = keystone.Ks(keystone.KS_ARCH_ARM64, keystone.KS_MODE_LITTLE_ENDIAN)

    def __init__(self, asm_template: str, versions: dict[str, AsmVersion]) -> None:
        self.asm_template = asm_template
        self.versions = versions

    def _asm(self, version: str) -> bytes:
        return self.asm_template.format_map(self.versions[version].replacements).encode("ascii")

    def _data(self, version: str) -> bytes:
        encoding, count = self.assembler.asm(self._asm(version), self.versions[version].offset, True)
        return encoding

    def patch(self, version: str) -> tuple[int, bytes]:
        if version not in self.versions:
            raise RuntimeError(f"Unsupported version: {version}")
        return self.versions[version].offset, self._data(version)


def _patch_corpius(patch: ips.Patch, version: str) -> None:
    # patches corpius to not give the phantom cloak, and not to display the
    # "Upgrading suit for Aeion compatibility" message which causes softlocks
    grant_item_none = VersionedPatch(
        {
            "1.0.0": (0x00D94890, bytes.fromhex("A13F00D0 21D81591")),
            "2.1.0": (0x00DA7380, bytes.fromhex("81410090 21B82091")),
        }
    )
    stub_aeion_message = VersionedPatch(
        {
            "1.0.0": (0x011A1F4C, NOP),
            "2.1.0": (0x011E7F1C, NOP),
        }
    )

    for p in [grant_item_none, stub_aeion_message]:
        offset, data = p[version]
        patch.add_record(offset, data)


def _add_version_sentinel(patch: ips.Patch, version: str) -> None:
    # Replace `IsInSTEAM_PC_FINAL_RETAIL` with a custom name, so lua code can know if the exefs was properly patched
    randomized_sentinel = {
        "1.0.0": (0x0158C3C2, b"HasRandomizerPatches\x00"),
        "2.1.0": (0x015D9780, b"HasRandomizerPatches\x00"),
    }

    offset, data = randomized_sentinel[version]
    patch.add_record(offset, data)


debug_input = AsmPatch(
    patches_source.joinpath("debug_input.s").read_text(),
    {
        "1.0.0": AsmVersion(
            0x010525F0,
            {
                "getNpadState1": "0x011f3630",
                "getNpadState2": "0x011f3640",
                "lua_pushinteger": "0x01060730",
            },
        ),
        "2.1.0": AsmVersion(
            0x010943A0,
            {
                "getNpadState1": "0x012393d0",
                "getNpadState2": "0x012393e0",
                "lua_pushinteger": "0x010a25f0",
            },
        ),
    },
)


def _add_debug_input(patch: ips.Patch, version: str) -> None:
    offset, data = debug_input.patch(version)
    if offset is not None:
        patch.add_record(offset, data)


def _patch_door_lock_buffer(patch: ips.Patch, version: str) -> None:
    """Update capacities in unknown allocator to avoid doorlock crash
    changes size of buffer inside data field initializer (I think)
    size of linked-list buffer increased from 500 to 1000.
    if 0x33250c in 1.0.0 is crashing, it's likely that this is still too small.
    original instruction: MOV w2,#0x1f4
    patched instruction: MOV w2,#0x3e8
    """
    buffer_size = {
        "1.0.0": (0x00AE6F70, bytes.fromhex("027D8052")),
        "2.1.0": (0x00AE9D70, bytes.fromhex("027D8052")),
    }

    offset, data = buffer_size[version]
    patch.add_record(offset, data)


def _patch_heat_room_damage(patch: ips.Patch, version: str) -> None:
    # in CHeatRoomComponent::CanDamage, skip gravity suit check by jumping to final check in function
    # b #0x64
    can_damage = {
        "1.0.0": (0x00A25248, bytes.fromhex("19000014")),
        "2.1.0": (0x00A27A88, bytes.fromhex("19000014")),
    }

    # in samus's LIFE, remove the HEAT|LAVA damage source check
    # tbnz w8,#1; tst w8,wzr
    gravity_heat_protection = {
        "1.0.0": (0x011232AC, bytes.fromhex("88020837 1F011F6A")),
        "2.1.0": (0x01167148, bytes.fromhex("88020837 1F011F6A")),
    }

    for p in [can_damage, gravity_heat_protection]:
        offset, data = p[version]
        patch.add_record(offset, data)


def create_patch(version: str) -> bytes:
    patch = NSOPatch()
    _patch_corpius(patch, version)
    _add_version_sentinel(patch, version)
    _add_debug_input(patch, version)
    _patch_door_lock_buffer(patch, version)
    _patch_heat_room_damage(patch, version)
    return bytes(patch)


def main() -> None:
    exefs_patches: Path = this_folder.parent.joinpath("src", "open_dread_rando", "files", "exefs_patches")

    exefs_patches.mkdir(parents=True, exist_ok=True)

    for version, exefs_hash in VERSIONS.items():
        exefs_patches.joinpath(f"{exefs_hash}.ips").write_bytes(create_patch(version))


if __name__ == "__main__":
    main()
