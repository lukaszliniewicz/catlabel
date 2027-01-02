from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from catlabel.transport.bluetooth import SppBackend
from catlabel.vendors.generic.client import (
    GenericClient,
    _blackening_level_for_density,
    _GenericBackendConnection,
)
from catlabel.vendors.generic.models import PrinterModelRegistry


class _AttachBackend(SppBackend):
    def __init__(self) -> None:
        super().__init__()
        self.attach_calls: list[tuple[object, float]] = []

    async def attach_runtime_controller(
        self,
        runtime_controller: object,
        *,
        timeout: float = 1.0,
    ) -> None:
        self.attach_calls.append((runtime_controller, timeout))


class GenericClientContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_backend_runtime_attach_is_awaited_and_forwards_timeout(self) -> None:
        backend = _AttachBackend()
        connection = _GenericBackendConnection(backend, chunk_size=64, delay_ms=0)
        controller = object()

        await connection.attach_runtime_controller(controller, timeout=0.25)

        self.assertEqual(backend.attach_calls, [(controller, 0.25)])

    def test_a_catalog_without_any_model_is_refused(self) -> None:
        with (
            patch.object(PrinterModelRegistry, "get", return_value=None),
            self.assertRaises(HTTPException) as raised,
        ):
            GenericClient(
                SimpleNamespace(name="", address="", model=None),
                {"model_id": "missing"},
                None,
                None,
            )
        self.assertEqual(raised.exception.status_code, 500)
        self.assertEqual(raised.exception.detail, "Unable to resolve printer model.")

    def test_a_density_is_mapped_to_the_nearest_of_five_levels(self) -> None:
        for levels in (None, (50, 100, 150)):
            for density, level in ((50, 1), (99, 2), (100, 3), (101, 4), (150, 5)):
                with self.subTest(levels=levels, density=density):
                    self.assertEqual(
                        _blackening_level_for_density(density, levels), level
                    )


if __name__ == "__main__":
    unittest.main()
