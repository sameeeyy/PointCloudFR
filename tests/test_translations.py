"""The French translation must match the strings used in the code."""

import ast
import xml.etree.ElementTree as ET
from pathlib import Path

PLUGIN = Path(__file__).parent.parent / "point_cloud_fr"


def _tr_literals(filename):
    tree = ast.parse((PLUGIN / filename).read_text(encoding="utf-8"))
    return {
        node.args[0].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and getattr(node.func, "attr", "") == "tr"
        and isinstance(node.args[0], ast.Constant)
    }


def test_no_missing_or_obsolete_translation():
    from point_cloud_fr.utils.config import (
        DATA_TYPE_OPTIONS,
        RESOLUTION_OPTIONS,
        STRATEGY_OPTIONS,
    )

    root = ET.parse(PLUGIN / "i18n" / "PointCloudFR_fr.ts").getroot()
    translated = {
        context.findtext("name"): {
            m.findtext("source") for m in context.iter("message")
        }
        for context in root.iter("context")
    }
    assert translated == {
        "Processing": _tr_literals("lidar_algorithm.py")
        | _tr_literals("resolution_widget.py")
        | set(DATA_TYPE_OPTIONS)
        | set(RESOLUTION_OPTIONS)
        | set(STRATEGY_OPTIONS),
        "LidarPlugin": _tr_literals("__init__.py"),
    }
