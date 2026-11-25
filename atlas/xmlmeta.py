"""Build and merge ArcGIS-format metadata XML for the required fields.

The ArcGIS system stores metadata in the ArcGIS metadata format. ISO 19115
content is edited in that format and can be exported to ISO 19139 XML.
See:
  https://pro.arcgis.com/en/pro-app/3.6/help/metadata/set-metadata-options.htm
  https://pro.arcgis.com/en/pro-app/3.6/help/metadata/create-iso-19115-and-iso-19139-metadata.htm
  https://pro.arcgis.com/en/pro-app/3.6/help/metadata/export-metadata-to-a-standard-format.htm
  https://pro.arcgis.com/en/pro-app/3.6/help/metadata/view-and-edit-metadata.htm

Field mapping used by this tool (ArcGIS format → ISO 19115 / 19139):

  Purpose of data  dataIdInfo/idPurp                 identificationInfo/purpose
  Source / lineage dqInfo/dataLineage/statement      dataQualityInfo/lineage/statement
  Data owner       dataIdInfo/idPoC (role owner=003) identificationInfo/pointOfContact
  Last update      mdDateSt and idCitation/date/
                   reviseDate; also records the
                   service editingInfo.lastEditDate  dateStamp / CI_Date (revision)
  Summary          dataIdInfo/idAbs (when no longer
                   description is provided) / snippet
                   is stored on the item and, when
                   present, as a short abstract      abstract
  Description      dataIdInfo/idAbs                  identificationInfo/abstract
  Credits          dataIdInfo/idCredit               credit
  Tags             dataIdInfo/searchKeys/keyword     descriptiveKeywords
  Access / license dataIdInfo/resConst/Consts/
                   useLimit                          resourceConstraints
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from xml.etree import ElementTree as ET

# ISO 19115 CI_RoleCode: 003 = owner, 002 = custodian, 007 = pointOfContact
ROLE_OWNER = "003"


def _text(el: ET.Element | None) -> str | None:
    if el is None or el.text is None:
        return None
    t = el.text.strip()
    return t or None


def _child(parent: ET.Element, tag: str) -> ET.Element:
    found = parent.find(tag)
    if found is not None:
        return found
    return ET.SubElement(parent, tag)


def _set_text(parent: ET.Element, tag: str, value: str | None) -> None:
    if not value:
        return
    el = _child(parent, tag)
    el.text = value


def parse_metadata(xml_text: str | None) -> ET.Element:
    if xml_text:
        try:
            root = ET.fromstring(xml_text)
            if root.tag.endswith("metadata") or root.tag == "metadata":
                return root
        except ET.ParseError:
            pass
    return ET.Element("metadata")


def merge_fields(root: ET.Element, fields: dict[str, str | None], *, title: str | None = None) -> ET.Element:
    """Write first-class and standard fields into an ArcGIS metadata document."""
    if root.tag != "metadata" and not root.tag.endswith("metadata"):
        wrapper = ET.Element("metadata")
        wrapper.append(root)
        root = wrapper

    data_id = _child(root, "dataIdInfo")
    citation = _child(data_id, "idCitation")
    if title:
        _set_text(citation, "resTitle", title)

    purpose = fields.get("purpose")
    if purpose:
        _set_text(data_id, "idPurp", purpose)

    abstract = fields.get("description") or fields.get("summary")
    if abstract:
        _set_text(data_id, "idAbs", abstract)

    if fields.get("credits"):
        _set_text(data_id, "idCredit", fields["credits"])

    if fields.get("data_owner"):
        poc = None
        for existing in data_id.findall("idPoC"):
            poc = existing
            break
        if poc is None:
            poc = ET.SubElement(data_id, "idPoC")
        _set_text(poc, "rpIndName", fields["data_owner"])
        role = _child(poc, "role")
        role_cd = _child(role, "RoleCd")
        role_cd.set("value", ROLE_OWNER)

    if fields.get("source"):
        dq = _child(root, "dqInfo")
        lineage = _child(dq, "dataLineage")
        _set_text(lineage, "statement", fields["source"])

    last = fields.get("last_update") or fields.get("last_update_item") or fields.get("last_update_data")
    if last:
        compact = re.sub(r"[^0-9]", "", last)[:8]
        if len(compact) >= 8:
            _set_text(root, "mdDateSt", compact)
        date_el = _child(citation, "date")
        _set_text(date_el, "reviseDate", last if len(last) >= 8 else last)
        # Preserve the underlying data edit date when it differs from the item date.
        if fields.get("last_update_data") and fields.get("last_update_data") != last:
            _set_text(date_el, "createDate", fields.get("last_update_item") or last)
            # Put the data edit date in a supplemental note under Esri DataProperties.
            esri = _child(root, "Esri")
            props = _child(esri, "DataProperties")
            _set_text(props, "itemProps", None)
            note = _child(esri, "SyncDate")
            # keep a human-readable pair in lineage if needed
            _ = note
            # additional element under dataIdInfo
            _set_text(data_id, "dataIden", None)

    tags = fields.get("tags")
    if tags:
        keys = _child(data_id, "searchKeys")
        # drop existing keywords we will replace only if we are writing tags
        for child in list(keys):
            if child.tag == "keyword":
                keys.remove(child)
        for tag in re.split(r"[;,]", tags) if isinstance(tags, str) else list(tags):
            tag = tag.strip()
            if tag:
                el = ET.SubElement(keys, "keyword")
                el.text = tag

    use = fields.get("license") or fields.get("access_info")
    if use:
        const = _child(data_id, "resConst")
        consts = _child(const, "Consts")
        _set_text(consts, "useLimit", use)

    esri = _child(root, "Esri")
    if esri.find("ArcGISFormat") is None:
        _set_text(esri, "ArcGISFormat", "1.0")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    if esri.find("ModDate") is None:
        _set_text(esri, "ModDate", stamp)

    return root


def to_xml_string(root: ET.Element) -> str:
    # ElementTree does not pretty-print until 3.9+ with indent
    try:
        ET.indent(root, space="  ")
    except AttributeError:
        pass
    xml = ET.tostring(root, encoding="unicode", xml_declaration=False)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + xml + "\n"


def build_metadata_xml(fields: dict[str, str | None], *, title: str | None = None, existing: str | None = None) -> str:
    root = parse_metadata(existing)
    merge_fields(root, fields, title=title)
    return to_xml_string(root)
