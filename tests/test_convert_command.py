import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bot.extensions.utils.commands.user_commands.convert import (
    _convert_value,
    convert,
    convert_distance,
    convert_temperature,
    convert_time,
    convert_storage,
    convert_weight,
    convert_speed,
    convert_volume,
    convert_audio,
)


class ConvertValueTests(unittest.TestCase):
    def test_time_conversion(self) -> None:
        self.assertEqual(_convert_value(2, "hours", "minutes"), 120)

    def test_distance_conversion(self) -> None:
        self.assertAlmostEqual(_convert_value(1, "mile", "km"), 1.609344)

    def test_temperature_conversion(self) -> None:
        self.assertAlmostEqual(_convert_value(100, "c", "f"), 212)
        self.assertAlmostEqual(_convert_value(32, "fahrenheit", "kelvin"), 273.15)

    def test_storage_conversion(self) -> None:
        self.assertEqual(_convert_value(1, "MB", "KB"), 1000)
        self.assertEqual(_convert_value(1, "GiB", "MiB"), 1024)

    def test_weight_conversion(self) -> None:
        self.assertAlmostEqual(_convert_value(1, "kg", "lb"), 2.2046226218487757)

    def test_speed_conversion(self) -> None:
        self.assertAlmostEqual(_convert_value(100, "km/h", "mph"), 62.13711922373339)

    def test_volume_conversions(self) -> None:
        self.assertAlmostEqual(_convert_value(1, "cup", "tbsp"), 16)
        self.assertAlmostEqual(_convert_value(1, "tbsp", "tsp"), 3)
        self.assertAlmostEqual(_convert_value(1, "gal", "l"), 3.785411784)

    def test_audio_conversions(self) -> None:
        self.assertAlmostEqual(_convert_value(0, "dbm", "mw"), 1)
        self.assertAlmostEqual(_convert_value(30, "dbm", "w"), 1)
        self.assertAlmostEqual(_convert_value(10, "db", "ratio"), 10)
        self.assertAlmostEqual(_convert_value(20, "dbamplitude", "ratio"), 100)

    def test_mismatched_categories_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Cannot convert"):
            _convert_value(1, "meters", "seconds")

    def test_unknown_unit_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unknown unit"):
            _convert_value(1, "bananas", "kg")


class ConvertCommandTests(unittest.IsolatedAsyncioTestCase):
    def test_convert_is_a_group_with_category_subcommands(self) -> None:
        self.assertEqual(
            {command.name for command in convert.commands},
            {
                "time",
                "distance",
                "temperature",
                "storage",
                "weight",
                "speed",
                "volume",
                "audio",
            },
        )

    def test_unit_parameters_have_choices(self) -> None:
        subcommands = (
            convert_time,
            convert_distance,
            convert_temperature,
            convert_storage,
            convert_weight,
            convert_speed,
            convert_volume,
            convert_audio,
        )
        for subcommand in subcommands:
            parameters = {parameter.name: parameter for parameter in subcommand.app_command.parameters}
            self.assertGreater(len(parameters["input_unit"].choices), 0)
            self.assertGreater(len(parameters["output_unit"].choices), 0)

    async def test_convert_callback_sends_result(self) -> None:
        ctx = SimpleNamespace(send=AsyncMock())

        await convert_temperature.callback(ctx, 32, "F", "C")

        ctx.send.assert_awaited_once()
        view = ctx.send.await_args.kwargs["view"]
        container = view.children[0]
        heading, _, input_value, _, output_value = container.children
        self.assertEqual(heading.content, "## Convert Fahrenheit to Celsius")
        self.assertIn("```text", input_value.content)
        self.assertIn("32 Fahrenheit", input_value.content)
        self.assertIn("```text", output_value.content)
        self.assertIn("0 Celsius", output_value.content)

    async def test_convert_callback_rejects_mismatched_units(self) -> None:
        ctx = SimpleNamespace(send=AsyncMock())

        await convert_distance.callback(ctx, 10, "meters", "seconds")

        ctx.send.assert_awaited_once()
        self.assertIn("distance", ctx.send.await_args.args[0])


if __name__ == "__main__":
    unittest.main()
