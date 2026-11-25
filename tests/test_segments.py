from atlas.segments import assign_segment

RULES = {
    "ElecDist": {"keywords": ["electric distribution", "feeder"], "folders": ["ElecDist"]},
    "ElecTrans": {"keywords": ["electric transmission"], "folders": ["ElecTrans"]},
    "GasDist": {"keywords": ["gas distribution"], "folders": ["GasDist"]},
    "GasTrans": {"keywords": ["gas transmission", "pipeline"], "folders": ["GasTrans"]},
    "Fiber": {"keywords": ["fiber", "optic"], "folders": ["Fiber"]},
    "Shared": {"keywords": ["basemap"], "folders": ["Shared"], "default": True},
}


def test_keyword_and_folder_rules():
    assert assign_segment(RULES, name="Primary Feeder Map") == "ElecDist"
    assert assign_segment(RULES, name="Something", folder="ElecTrans") == "ElecTrans"
    assert assign_segment(RULES, name="Gas distribution valves") == "GasDist"
    assert assign_segment(RULES, url="https://example.com/arcgis/rest/services/GasTrans/Pipelines/MapServer") == "GasTrans"
    assert assign_segment(RULES, name="Fiber backbone") == "Fiber"
    assert assign_segment(RULES, name="Corporate basemap") == "Shared"
    assert assign_segment(RULES, name="Unrelated dataset") == "Shared"
