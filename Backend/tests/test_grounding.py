import pytest
from internals.core.grounding import ground
from internals.core.recipe import Ingredient, Recipe


def make(**fields):
    base = dict(title="x", ingredients=[Ingredient(name="sel", quantity=None)], steps=["Cuire"])
    return Recipe(**{**base, **fields})


@pytest.mark.parametrize(
    "value,source,kept",
    [
        ("5 min", "bake for 50 minutes", None),
        ("50 min", "bake for 50 minutes", "50 min"),
        ("9 min", "pendant neuf minutes", "9 min"),
        ("1h30", "cuire 1h30", "1h30"),
        ("3 min", "cook three minutes", "3 min"),
        ("quelques minutes", "quelques minutes", "quelques minutes"),
        (None, "rien", None),
    ],
)
def test_times_and_servings_must_come_from_the_video(value, source, kept):
    recipe = ground(make(prep_time=value, cook_time=value, servings=value), source)
    assert (recipe.prep_time, recipe.cook_time, recipe.servings) == (kept, kept, kept)


@pytest.mark.parametrize(
    "step,source,expected",
    [
        ("Cuire à 350°C 50 min", "bake at 350", "Cuire à 350°F 50 min"),
        ("Cuire à 350 °C", "bake at 350 degrees", "Cuire à 350°F"),
        ("Cuire à 180°C", "180 degrés", "Cuire à 180°C"),
        ("Cuire à 450°C", "four à pizza à 450 degrés", "Cuire à 450°C"),
        ("Cuire à 400°C", "au four à pizza à 400°C", "Cuire à 400°C"),
    ],
)
def test_impossible_celsius_is_fahrenheit(step, source, expected):
    assert ground(make(steps=[step]), source).steps == [expected]
