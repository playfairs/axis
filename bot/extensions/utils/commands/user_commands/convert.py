from math import isfinite, log10

from discord import app_commands

from bot.base.imports import DEFAULT_CONTAINER_COLOR, commands, discord


TIME_UNITS = {
    "ns": ("nanosecond", 1e-9),
    "us": ("microsecond", 1e-6),
    "microsecond": ("microsecond", 1e-6),
    "ms": ("millisecond", 1e-3),
    "s": ("second", 1.0),
    "sec": ("second", 1.0),
    "second": ("second", 1.0),
    "m": ("minute", 60.0),
    "min": ("minute", 60.0),
    "minute": ("minute", 60.0),
    "h": ("hour", 3600.0),
    "hr": ("hour", 3600.0),
    "hour": ("hour", 3600.0),
    "d": ("day", 86400.0),
    "day": ("day", 86400.0),
    "wk": ("week", 604800.0),
    "week": ("week", 604800.0),
    "mo": ("month", 2629746.0),
    "month": ("month", 2629746.0),
    "yr": ("year", 31556952.0),
    "year": ("year", 31556952.0),
}

DISTANCE_UNITS = {
    "mm": ("millimeter", 0.001),
    "millimeter": ("millimeter", 0.001),
    "cm": ("centimeter", 0.01),
    "centimeter": ("centimeter", 0.01),
    "m": ("meter", 1.0),
    "meter": ("meter", 1.0),
    "km": ("kilometer", 1000.0),
    "kilometer": ("kilometer", 1000.0),
    "in": ("inch", 0.0254),
    "inch": ("inch", 0.0254),
    "ft": ("foot", 0.3048),
    "foot": ("foot", 0.3048),
    "yd": ("yard", 0.9144),
    "yard": ("yard", 0.9144),
    "mi": ("mile", 1609.344),
    "mile": ("mile", 1609.344),
    "nmi": ("nautical mile", 1852.0),
    "nauticalmile": ("nautical mile", 1852.0),
}

STORAGE_UNITS = {
    "bit": ("bit", 0.125),
    "b": ("byte", 1.0),
    "byte": ("byte", 1.0),
    "kb": ("kilobyte", 1000.0),
    "kilobyte": ("kilobyte", 1000.0),
    "mb": ("megabyte", 1000.0**2),
    "megabyte": ("megabyte", 1000.0**2),
    "gb": ("gigabyte", 1000.0**3),
    "gigabyte": ("gigabyte", 1000.0**3),
    "tb": ("terabyte", 1000.0**4),
    "terabyte": ("terabyte", 1000.0**4),
    "pb": ("petabyte", 1000.0**5),
    "petabyte": ("petabyte", 1000.0**5),
    "kib": ("kibibyte", 1024.0),
    "kibibyte": ("kibibyte", 1024.0),
    "mib": ("mebibyte", 1024.0**2),
    "mebibyte": ("mebibyte", 1024.0**2),
    "gib": ("gibibyte", 1024.0**3),
    "gibibyte": ("gibibyte", 1024.0**3),
    "tib": ("tebibyte", 1024.0**4),
    "tebibyte": ("tebibyte", 1024.0**4),
}

WEIGHT_UNITS = {
    "mg": ("milligram", 0.000001),
    "milligram": ("milligram", 0.000001),
    "g": ("gram", 0.001),
    "gram": ("gram", 0.001),
    "kg": ("kilogram", 1.0),
    "kilogram": ("kilogram", 1.0),
    "t": ("tonne", 1000.0),
    "tonne": ("tonne", 1000.0),
    "metricton": ("tonne", 1000.0),
    "oz": ("ounce", 0.028349523125),
    "ounce": ("ounce", 0.028349523125),
    "lb": ("pound", 0.45359237),
    "lbs": ("pound", 0.45359237),
    "pound": ("pound", 0.45359237),
    "st": ("stone", 6.35029318),
    "stone": ("stone", 6.35029318),
}

SPEED_UNITS = {
    "mps": ("meter per second", 1.0),
    "m/s": ("meter per second", 1.0),
    "meterpersecond": ("meter per second", 1.0),
    "kph": ("kilometer per hour", 1.0 / 3.6),
    "km/h": ("kilometer per hour", 1.0 / 3.6),
    "kilometerperhour": ("kilometer per hour", 1.0 / 3.6),
    "mph": ("mile per hour", 0.44704),
    "mileperhour": ("mile per hour", 0.44704),
    "fps": ("foot per second", 0.3048),
    "ft/s": ("foot per second", 0.3048),
    "footpersecond": ("foot per second", 0.3048),
    "knot": ("knot", 0.5144444444444445),
    "kn": ("knot", 0.5144444444444445),
}

VOLUME_UNITS = {
    "ml": ("milliliter", 0.001),
    "milliliter": ("milliliter", 0.001),
    "l": ("liter", 1.0),
    "liter": ("liter", 1.0),
    "litre": ("liter", 1.0),
    "tsp": ("teaspoon", 0.00492892159375),
    "teaspoon": ("teaspoon", 0.00492892159375),
    "tbsp": ("tablespoon", 0.01478676478125),
    "tablespoon": ("tablespoon", 0.01478676478125),
    "floz": ("fluid ounce", 0.0295735295625),
    "fl oz": ("fluid ounce", 0.0295735295625),
    "fluidounce": ("fluid ounce", 0.0295735295625),
    "cup": ("cup", 0.2365882365),
    "cups": ("cup", 0.2365882365),
    "pt": ("pint", 0.473176473),
    "pint": ("pint", 0.473176473),
    "qt": ("quart", 0.946352946),
    "quart": ("quart", 0.946352946),
    "gal": ("gallon", 3.785411784),
    "gallon": ("gallon", 3.785411784),
}

AUDIO_UNITS = {
    "db": "decibel",
    "decibel": "decibel",
    "dbamplitude": "decibel amplitude",
    "dbamplitudegain": "decibel amplitude",
    "ratio": "power ratio",
    "powerratio": "power ratio",
    "dbm": "decibel-milliwatt",
    "dbmw": "decibel-milliwatt",
    "dbw": "decibel-watt",
    "w": "watt",
    "watt": "watt",
    "mw": "milliwatt",
    "milliwatt": "milliwatt",
}

TEMPERATURE_UNITS = {
    "c": "celsius",
    "celsius": "celsius",
    "degc": "celsius",
    "°c": "celsius",
    "f": "fahrenheit",
    "fahrenheit": "fahrenheit",
    "degf": "fahrenheit",
    "°f": "fahrenheit",
    "k": "kelvin",
    "kelvin": "kelvin",
    "r": "rankine",
    "rankine": "rankine",
    "degr": "rankine",
    "°r": "rankine",
}

UNIT_MAPS = {
    "time": TIME_UNITS,
    "distance": DISTANCE_UNITS,
    "storage": STORAGE_UNITS,
    "weight": WEIGHT_UNITS,
    "speed": SPEED_UNITS,
    "volume": VOLUME_UNITS,
    "audio": AUDIO_UNITS,
    "temperature": TEMPERATURE_UNITS,
}


def _normalize_unit(unit: str) -> str:
    normalized = unit.strip().lower().replace(" ", "").replace("_", "")
    normalized = normalized.replace("°", "°")
    normalized = normalized.replace("−", "-")
    if normalized.endswith("s") and normalized not in {
        "ms",
        "us",
        "ns",
        "kph",
        "mph",
        "fps",
        "lbs",
    }:
        singular = normalized[:-1]
        for unit_map in (
            TIME_UNITS,
            DISTANCE_UNITS,
            STORAGE_UNITS,
            WEIGHT_UNITS,
            SPEED_UNITS,
            VOLUME_UNITS,
        ):
            if singular in unit_map:
                return singular
    return normalized


def _resolve_unit(unit: str) -> tuple[str, object]:
    normalized = _normalize_unit(unit)
    if normalized in TEMPERATURE_UNITS:
        return "temperature", TEMPERATURE_UNITS[normalized]

    for category, unit_map in UNIT_MAPS.items():
        if category == "temperature":
            continue
        if normalized in unit_map:
            return category, unit_map[normalized]
    raise ValueError(f"Unknown unit: {unit}")


def _temperature_to_celsius(value: float, unit: str) -> float:
    if unit == "celsius":
        return value
    if unit == "fahrenheit":
        return (value - 32.0) * 5.0 / 9.0
    if unit == "kelvin":
        return value - 273.15
    if unit == "rankine":
        return (value - 491.67) * 5.0 / 9.0
    raise ValueError(f"Unknown temperature unit: {unit}")


def _celsius_to_temperature(value: float, unit: str) -> float:
    if unit == "celsius":
        return value
    if unit == "fahrenheit":
        return value * 9.0 / 5.0 + 32.0
    if unit == "kelvin":
        return value + 273.15
    if unit == "rankine":
        return (value + 273.15) * 9.0 / 5.0
    raise ValueError(f"Unknown temperature unit: {unit}")


def _audio_to_power_ratio(value: float, unit: str) -> float:
    if unit == "decibel":
        return 10.0 ** (value / 10.0)
    if unit == "decibel amplitude":
        return 10.0 ** (value / 10.0)
    if unit == "power ratio":
        if value < 0:
            raise ValueError("Power ratio cannot be negative.")
        return value
    if unit == "decibel-milliwatt":
        return 10.0 ** (value / 10.0) / 1000.0
    if unit == "decibel-watt":
        return 10.0 ** (value / 10.0)
    if unit == "watt":
        if value < 0:
            raise ValueError("Power cannot be negative.")
        return value
    if unit == "milliwatt":
        if value < 0:
            raise ValueError("Power cannot be negative.")
        return value / 1000.0
    raise ValueError(f"Unknown audio unit: {unit}")


def _power_ratio_to_audio(value: float, unit: str) -> float:
    if value <= 0:
        if unit == "power ratio":
            if value == 0:
                return 0.0
            raise ValueError("Power ratio cannot be negative.")
        raise ValueError("Logarithmic audio units require a positive value.")

    if unit == "decibel":
        return 10.0 * log10(value)
    if unit == "decibel amplitude":
        return 20.0 * log10(value**0.5)
    if unit == "power ratio":
        return value
    if unit == "decibel-milliwatt":
        return 10.0 * log10(value * 1000.0)
    if unit == "decibel-watt":
        return 10.0 * log10(value)
    if unit == "watt":
        return value
    if unit == "milliwatt":
        return value * 1000.0
    raise ValueError(f"Unknown audio unit: {unit}")


def convert_value(value: float, input_unit: str, output_unit: str) -> float:
    if not isfinite(value):
        raise ValueError("Value must be a finite number.")

    input_category, input_data = _resolve_unit(input_unit)
    output_category, output_data = _resolve_unit(output_unit)
    if input_category != output_category:
        raise ValueError(
            f"Cannot convert {input_category} units to {output_category} units."
        )

    if input_category == "temperature":
        return _celsius_to_temperature(
            _temperature_to_celsius(value, str(input_data)),
            str(output_data),
        )

    if input_category == "audio":
        power_ratio = _audio_to_power_ratio(value, str(input_data))
        return _power_ratio_to_audio(power_ratio, str(output_data))

    input_name, input_factor = input_data
    output_name, output_factor = output_data
    del input_name, output_name
    return value * float(input_factor) / float(output_factor)


def _convert_value(value: float, input_unit: str, output_unit: str) -> float:
    return convert_value(value, input_unit, output_unit)


def _format_number(value: float) -> str:
    if abs(value) < 1e-12:
        value = 0.0
    formatted = format(value, ".12g")
    return formatted


def unit_display_name(unit: str) -> str:
    category, unit_data = _resolve_unit(unit)
    if category == "temperature":
        return str(unit_data).title()
    if category == "audio":
        names = {
            "decibel": "Decibels (power)",
            "decibel amplitude": "Decibels (amplitude)",
            "power ratio": "Power ratio",
            "decibel-milliwatt": "dBm",
            "decibel-watt": "dBW",
            "watt": "Watts",
            "milliwatt": "Milliwatts",
        }
        return names[str(unit_data)]

    canonical_name = unit_data[0]
    return canonical_name.title()


class ConvertView(discord.ui.LayoutView):
    def __init__(
        self,
        value: float,
        input_unit: str,
        output_unit: str,
        result: float,
    ) -> None:
        super().__init__()
        input_unit = input_unit.strip()
        output_unit = output_unit.strip()
        input_name = unit_display_name(input_unit)
        output_name = unit_display_name(output_unit)
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(
                    content=f"## Convert {input_name} to {output_name}"
                ),
                discord.ui.Separator(
                    visible=True,
                    spacing=discord.SeparatorSpacing.small,
                ),
                discord.ui.TextDisplay(
                    content=(
                        "```text\n"
                        f"{_format_number(value)} {input_name}\n"
                        "```"
                    )
                ),
                discord.ui.Separator(
                    visible=True,
                    spacing=discord.SeparatorSpacing.small,
                ),
                discord.ui.TextDisplay(
                    content=(
                        "```text\n"
                        f"{_format_number(result)} {output_name}\n"
                        "```"
                    )
                ),
                accent_color=DEFAULT_CONTAINER_COLOR,
            )
        )


@commands.hybrid_group(
    name="convert",
    aliases=("conversion",),
    invoke_without_command=True,
    description="Convert values between units.",
)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
@app_commands.allowed_installs(guilds=True, users=True)
async def convert(ctx: commands.Context) -> None:
    await ctx.send(
        "Use `convert time`, `convert distance`, `convert temperature`, "
        "`convert storage`, `convert weight`, `convert speed`, or "
        "`convert volume` and `convert audio`.",
        allowed_mentions=discord.AllowedMentions.none(),
    )


async def _send_category_conversion(
    ctx: commands.Context,
    category: str,
    value: float,
    input_unit: str,
    output_unit: str,
) -> None:
    if not isfinite(value):
        await ctx.send("The value must be a finite number.")
        return

    try:
        input_category, _ = _resolve_unit(input_unit)
        output_category, _ = _resolve_unit(output_unit)
        if input_category != category or output_category != category:
            await ctx.send(
                f"Use units from the **{category}** category for "
                "`/convert " + category + "`.",
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return
        result = convert_value(value, input_unit, output_unit)
    except ValueError as error:
        await ctx.send(str(error), allowed_mentions=discord.AllowedMentions.none())
        return

    await ctx.send(
        view=ConvertView(value, input_unit, output_unit, result),
        allowed_mentions=discord.AllowedMentions.none(),
    )


@convert.command(name="time", description="Convert time units.")
@app_commands.describe(
    value="The numeric value to convert.",
    input_unit="The time unit to convert from.",
    output_unit="The time unit to convert to.",
)
@app_commands.choices(
    input_unit=[
        app_commands.Choice(name="Nanoseconds", value="ns"),
        app_commands.Choice(name="Microseconds", value="us"),
        app_commands.Choice(name="Milliseconds", value="ms"),
        app_commands.Choice(name="Seconds", value="s"),
        app_commands.Choice(name="Minutes", value="min"),
        app_commands.Choice(name="Hours", value="h"),
        app_commands.Choice(name="Days", value="day"),
        app_commands.Choice(name="Weeks", value="week"),
        app_commands.Choice(name="Months", value="month"),
        app_commands.Choice(name="Years", value="year"),
    ],
    output_unit=[
        app_commands.Choice(name="Nanoseconds", value="ns"),
        app_commands.Choice(name="Microseconds", value="us"),
        app_commands.Choice(name="Milliseconds", value="ms"),
        app_commands.Choice(name="Seconds", value="s"),
        app_commands.Choice(name="Minutes", value="min"),
        app_commands.Choice(name="Hours", value="h"),
        app_commands.Choice(name="Days", value="day"),
        app_commands.Choice(name="Weeks", value="week"),
        app_commands.Choice(name="Months", value="month"),
        app_commands.Choice(name="Years", value="year"),
    ],
)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
@app_commands.allowed_installs(guilds=True, users=True)
async def convert_time(
    ctx: commands.Context,
    value: float,
    input_unit: str,
    output_unit: str,
) -> None:
    await _send_category_conversion(ctx, "time", value, input_unit, output_unit)


@convert.command(name="distance", description="Convert distance units.")
@app_commands.describe(
    value="The numeric value to convert.",
    input_unit="The distance unit to convert from.",
    output_unit="The distance unit to convert to.",
)
@app_commands.choices(
    input_unit=[
        app_commands.Choice(name="Millimeters", value="mm"),
        app_commands.Choice(name="Centimeters", value="cm"),
        app_commands.Choice(name="Meters", value="m"),
        app_commands.Choice(name="Kilometers", value="km"),
        app_commands.Choice(name="Inches", value="in"),
        app_commands.Choice(name="Feet", value="ft"),
        app_commands.Choice(name="Yards", value="yd"),
        app_commands.Choice(name="Miles", value="mi"),
        app_commands.Choice(name="Nautical miles", value="nmi"),
    ],
    output_unit=[
        app_commands.Choice(name="Millimeters", value="mm"),
        app_commands.Choice(name="Centimeters", value="cm"),
        app_commands.Choice(name="Meters", value="m"),
        app_commands.Choice(name="Kilometers", value="km"),
        app_commands.Choice(name="Inches", value="in"),
        app_commands.Choice(name="Feet", value="ft"),
        app_commands.Choice(name="Yards", value="yd"),
        app_commands.Choice(name="Miles", value="mi"),
        app_commands.Choice(name="Nautical miles", value="nmi"),
    ],
)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
@app_commands.allowed_installs(guilds=True, users=True)
async def convert_distance(
    ctx: commands.Context,
    value: float,
    input_unit: str,
    output_unit: str,
) -> None:
    await _send_category_conversion(ctx, "distance", value, input_unit, output_unit)


@convert.command(name="temperature", description="Convert temperature units.")
@app_commands.describe(
    value="The numeric value to convert.",
    input_unit="The temperature unit to convert from.",
    output_unit="The temperature unit to convert to.",
)
@app_commands.choices(
    input_unit=[
        app_commands.Choice(name="Celsius", value="c"),
        app_commands.Choice(name="Fahrenheit", value="f"),
        app_commands.Choice(name="Kelvin", value="k"),
        app_commands.Choice(name="Rankine", value="r"),
    ],
    output_unit=[
        app_commands.Choice(name="Celsius", value="c"),
        app_commands.Choice(name="Fahrenheit", value="f"),
        app_commands.Choice(name="Kelvin", value="k"),
        app_commands.Choice(name="Rankine", value="r"),
    ],
)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
@app_commands.allowed_installs(guilds=True, users=True)
async def convert_temperature(
    ctx: commands.Context,
    value: float,
    input_unit: str,
    output_unit: str,
) -> None:
    await _send_category_conversion(
        ctx,
        "temperature",
        value,
        input_unit,
        output_unit,
    )


@convert.command(name="storage", description="Convert storage units.")
@app_commands.describe(
    value="The numeric value to convert.",
    input_unit="The storage unit to convert from.",
    output_unit="The storage unit to convert to.",
)
@app_commands.choices(
    input_unit=[
        app_commands.Choice(name="Bits", value="bit"),
        app_commands.Choice(name="Bytes", value="b"),
        app_commands.Choice(name="Kilobytes", value="kb"),
        app_commands.Choice(name="Megabytes", value="mb"),
        app_commands.Choice(name="Gigabytes", value="gb"),
        app_commands.Choice(name="Terabytes", value="tb"),
        app_commands.Choice(name="Petabytes", value="pb"),
        app_commands.Choice(name="Kibibytes", value="kib"),
        app_commands.Choice(name="Mebibytes", value="mib"),
        app_commands.Choice(name="Gibibytes", value="gib"),
        app_commands.Choice(name="Tebibytes", value="tib"),
    ],
    output_unit=[
        app_commands.Choice(name="Bits", value="bit"),
        app_commands.Choice(name="Bytes", value="b"),
        app_commands.Choice(name="Kilobytes", value="kb"),
        app_commands.Choice(name="Megabytes", value="mb"),
        app_commands.Choice(name="Gigabytes", value="gb"),
        app_commands.Choice(name="Terabytes", value="tb"),
        app_commands.Choice(name="Petabytes", value="pb"),
        app_commands.Choice(name="Kibibytes", value="kib"),
        app_commands.Choice(name="Mebibytes", value="mib"),
        app_commands.Choice(name="Gibibytes", value="gib"),
        app_commands.Choice(name="Tebibytes", value="tib"),
    ],
)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
@app_commands.allowed_installs(guilds=True, users=True)
async def convert_storage(
    ctx: commands.Context,
    value: float,
    input_unit: str,
    output_unit: str,
) -> None:
    await _send_category_conversion(ctx, "storage", value, input_unit, output_unit)


@convert.command(name="weight", description="Convert weight units.")
@app_commands.describe(
    value="The numeric value to convert.",
    input_unit="The weight unit to convert from.",
    output_unit="The weight unit to convert to.",
)
@app_commands.choices(
    input_unit=[
        app_commands.Choice(name="Milligrams", value="mg"),
        app_commands.Choice(name="Grams", value="g"),
        app_commands.Choice(name="Kilograms", value="kg"),
        app_commands.Choice(name="Metric tonnes", value="t"),
        app_commands.Choice(name="Ounces", value="oz"),
        app_commands.Choice(name="Pounds", value="lb"),
        app_commands.Choice(name="Stone", value="st"),
    ],
    output_unit=[
        app_commands.Choice(name="Milligrams", value="mg"),
        app_commands.Choice(name="Grams", value="g"),
        app_commands.Choice(name="Kilograms", value="kg"),
        app_commands.Choice(name="Metric tonnes", value="t"),
        app_commands.Choice(name="Ounces", value="oz"),
        app_commands.Choice(name="Pounds", value="lb"),
        app_commands.Choice(name="Stone", value="st"),
    ],
)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
@app_commands.allowed_installs(guilds=True, users=True)
async def convert_weight(
    ctx: commands.Context,
    value: float,
    input_unit: str,
    output_unit: str,
) -> None:
    await _send_category_conversion(ctx, "weight", value, input_unit, output_unit)


@convert.command(name="speed", description="Convert speed units.")
@app_commands.describe(
    value="The numeric value to convert.",
    input_unit="The speed unit to convert from.",
    output_unit="The speed unit to convert to.",
)
@app_commands.choices(
    input_unit=[
        app_commands.Choice(name="Meters", value="mps"),
        app_commands.Choice(name="Kilometers", value="kph"),
        app_commands.Choice(name="Miles", value="mph"),
        app_commands.Choice(name="Feet", value="fps"),
        app_commands.Choice(name="Knots", value="kn"),
    ],
    output_unit=[
        app_commands.Choice(name="Meters", value="mps"),
        app_commands.Choice(name="Kilometers", value="kph"),
        app_commands.Choice(name="Miles", value="mph"),
        app_commands.Choice(name="Feet", value="fps"),
        app_commands.Choice(name="Knots", value="kn"),
    ],
)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
@app_commands.allowed_installs(guilds=True, users=True)
async def convert_speed(
    ctx: commands.Context,
    value: float,
    input_unit: str,
    output_unit: str,
) -> None:
    await _send_category_conversion(ctx, "speed", value, input_unit, output_unit)


@convert.command(name="volume", description="Convert volume units.")
@app_commands.describe(
    value="The numeric value to convert.",
    input_unit="The volume unit to convert from.",
    output_unit="The volume unit to convert to.",
)
@app_commands.choices(
    input_unit=[
        app_commands.Choice(name="Milliliters", value="ml"),
        app_commands.Choice(name="Liters", value="l"),
        app_commands.Choice(name="Teaspoons", value="tsp"),
        app_commands.Choice(name="Tablespoons", value="tbsp"),
        app_commands.Choice(name="Fluid ounces", value="floz"),
        app_commands.Choice(name="Cups", value="cup"),
        app_commands.Choice(name="Pints", value="pt"),
        app_commands.Choice(name="Quarts", value="qt"),
        app_commands.Choice(name="Gallons", value="gal"),
    ],
    output_unit=[
        app_commands.Choice(name="Milliliters", value="ml"),
        app_commands.Choice(name="Liters", value="l"),
        app_commands.Choice(name="Teaspoons", value="tsp"),
        app_commands.Choice(name="Tablespoons", value="tbsp"),
        app_commands.Choice(name="Fluid ounces", value="floz"),
        app_commands.Choice(name="Cups", value="cup"),
        app_commands.Choice(name="Pints", value="pt"),
        app_commands.Choice(name="Quarts", value="qt"),
        app_commands.Choice(name="Gallons", value="gal"),
    ],
)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
@app_commands.allowed_installs(guilds=True, users=True)
async def convert_volume(
    ctx: commands.Context,
    value: float,
    input_unit: str,
    output_unit: str,
) -> None:
    await _send_category_conversion(ctx, "volume", value, input_unit, output_unit)


@convert.command(name="audio", description="Convert audio and decibel units.")
@app_commands.describe(
    value="The numeric value to convert.",
    input_unit="The audio unit to convert from.",
    output_unit="The audio unit to convert to.",
)
@app_commands.choices(
    input_unit=[
        app_commands.Choice(name="Decibels (power)", value="db"),
        app_commands.Choice(name="Decibels (amplitude)", value="dbamplitude"),
        app_commands.Choice(name="Power ratio", value="ratio"),
        app_commands.Choice(name="dBm", value="dbm"),
        app_commands.Choice(name="dBW", value="dbw"),
        app_commands.Choice(name="Watts", value="w"),
        app_commands.Choice(name="Milliwatts", value="mw"),
    ],
    output_unit=[
        app_commands.Choice(name="Decibels (power)", value="db"),
        app_commands.Choice(name="Decibels (amplitude)", value="dbamplitude"),
        app_commands.Choice(name="Power ratio", value="ratio"),
        app_commands.Choice(name="dBm", value="dbm"),
        app_commands.Choice(name="dBW", value="dbw"),
        app_commands.Choice(name="Watts", value="w"),
        app_commands.Choice(name="Milliwatts", value="mw"),
    ],
)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
@app_commands.allowed_installs(guilds=True, users=True)
async def convert_audio(
    ctx: commands.Context,
    value: float,
    input_unit: str,
    output_unit: str,
) -> None:
    await _send_category_conversion(ctx, "audio", value, input_unit, output_unit)