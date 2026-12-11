"""Excel export of the frozen results of the current round (available after "Stop game").

The .xlsx file is written with the Python standard library only (zipfile + XML), so the server
needs no extra package. The file contains values only (no formulas), so it never changes after
download. It is built from the event log up to the moment of "Stop game"; clicks after Stop are
not included. Downloading the same round twice gives the same data, Export ID and checksum.
"""
import datetime
import hashlib
import io
import json
import re
import zipfile
from xml.sax.saxutils import escape

from KPIFunctions import APP_VERSION, KPI_VERSION, ROUND_NAMES, compute_round, load_events, round_info

DEFINITIONS = [
    ("Unit", "Round 1 and 2: a whole customer order. Round 3: one cylinder (one order line)."),
    ("Results frozen at", "Only events up to the moment of 'Stop game' are used."),
    ("OTD delivered (%)", "Orders delivered on time ÷ orders delivered × 100. An order is delivered when all its "
                          "order lines are dispatched; it is on time when the last dispatch ≤ due time."),
    ("OTD due in round (%)", "Orders delivered on time ÷ orders whose due time falls within the round × 100 "
                             "(orders not delivered by Stop count as not on time)."),
    ("Due time", "Exact: round start + due_time (seconds) from client_orders.csv."),
    ("Lead time from arrival", "Last dispatch of the order − arrival of the customer order (minutes)."),
    ("Lead time from release", "Last dispatch of the order − first release by the planner (minutes)."),
    ("Lateness", "Last dispatch − due time (minutes); negative = early."),
    ("Workstations", "WS1.1 (operations A–D) → WS1.2 (operations E–I) → WS2. WS1 columns = WS1.1 + WS1.2 of the "
                     "same unit (comparable with data recorded before the split)."),
    ("Cycle time per order", "Finish − Start at the workstation (seconds)."),
    ("Cycle time per cylinder", "Cycle time per order ÷ cylinders in the unit. Station averages exclude rework "
                                "visits; 'per cylinder avg' = sum of times ÷ sum of cylinders."),
    ("Takt (s)", "Round duration (Start→Stop) ÷ cylinders ordered by customers during the round."),
    ("Accepted cylinders", "All cylinders approved by Quality Control, including approvals after rework."),
    ("FPY (%)", "Cylinders without defect at their first inspection ÷ cylinders inspected × 100. In Round 1 and 2 "
                "the inspector enters how many cylinders of a disapproved order are defective."),
    ("Defective cylinders", "First inspection: defective cylinders found at the first inspection of each unit. "
                            "All inspections: also defects found again after rework. Defect rate = first ÷ inspected."),
    ("WIP", "Cylinders released by the planner and not yet dispatched; average is time-weighted over the round."),
    ("Waiting times", "Before WS1: picking finished → WS1 start. Before WS2: WS1 finish → WS2 start (in Round 1 "
                      "this includes pickup and transport by logistics). Before QC: WS2 finish → first quality "
                      "decision (Round 1: includes transport). Seconds, averaged over units."),
    ("Transport (Round 1)", "Logistics carries boxes WS1→WS2, WS2→Quality and Quality→Dispatch. Delivery is not "
                            "clicked, so transport time is part of the waiting time before the next station."),
    ("Checksum", "SHA-256 of the exported event log; identical data gives an identical checksum."),
]

# ---------------------------------------------------------------- minimal .xlsx writer (standard library)

STYLE_DEFAULT, STYLE_HEADER, STYLE_DATETIME, STYLE_NUMBER, STYLE_TITLE, STYLE_BOLD = 0, 1, 2, 3, 4, 5
_EXCEL_EPOCH = datetime.datetime(1899, 12, 30)
_ILLEGAL_XML = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')

_STYLES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy-mm-dd hh:mm:ss"/></numFmts>
<fonts count="4"><font><sz val="11"/><name val="Calibri"/></font>
<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>
<font><b/><sz val="14"/><name val="Calibri"/></font>
<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF315A92"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="6">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>
<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="2" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1"/>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""


def _col(index):
    letters = ''
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _cell_xml(ref, value, style=None):
    if value is None or value == '':
        return ''
    if isinstance(value, (dict, list)):
        value = json.dumps(value, default=str, ensure_ascii=False)
    if isinstance(value, bool):
        return f'<c r="{ref}" t="b"{_s(style)}><v>{int(value)}</v></c>'
    if isinstance(value, datetime.datetime):
        serial = (value - _EXCEL_EPOCH).total_seconds() / 86400
        return f'<c r="{ref}"{_s(STYLE_DATETIME if style is None else style)}><v>{serial:.10f}</v></c>'
    if isinstance(value, int):
        return f'<c r="{ref}"{_s(style)}><v>{value}</v></c>'
    if isinstance(value, float):
        return f'<c r="{ref}"{_s(STYLE_NUMBER if style is None else style)}><v>{repr(value)}</v></c>'
    text = escape(_ILLEGAL_XML.sub('', str(value)))
    return f'<c r="{ref}" t="inlineStr"{_s(style)}><is><t xml:space="preserve">{text}</t></is></c>'


def _s(style):
    return f' s="{style}"' if style else ''


def _sheet_xml(rows, widths, freeze_header, row_styles=None):
    """rows: list of lists of values; row_styles: {row_index: style} for whole rows."""
    row_styles = row_styles or {}
    parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">']
    if freeze_header:
        parts.append('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
                     'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>')
    parts.append('<cols>' + ''.join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>'
                                    for i, w in enumerate(widths)) + '</cols>')
    parts.append('<sheetData>')
    for r, values in enumerate(rows):
        style = row_styles.get(r)
        cells = ''.join(_cell_xml(f'{_col(c)}{r + 1}', v, style) for c, v in enumerate(values))
        parts.append(f'<row r="{r + 1}">{cells}</row>')
    parts.append('</sheetData>')
    # protects against accidental edits (no password; can be removed in Excel: Review > Unprotect Sheet)
    parts.append('<sheetProtection sheet="1" objects="1" scenarios="1"/>')
    parts.append('</worksheet>')
    return ''.join(parts)


def _write_xlsx(sheets):
    """sheets: list of (name, sheet_xml). Returns bytes of a valid .xlsx file."""
    names = [name for name, _ in sheets]
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                     '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                     + ''.join(f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                               for i in range(len(sheets))) + '</Types>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                 '</Relationships>')
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                + ''.join(f'<sheet name="{escape(n)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, n in enumerate(names))
                + '</sheets></workbook>')
    workbook_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                     + ''.join(f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i + 1}.xml"/>'
                               for i in range(len(sheets)))
                     + f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                     '</Relationships>')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', content_types)
        z.writestr('_rels/.rels', root_rels)
        z.writestr('xl/workbook.xml', workbook)
        z.writestr('xl/_rels/workbook.xml.rels', workbook_rels)
        z.writestr('xl/styles.xml', _STYLES_XML)
        for i, (_, xml) in enumerate(sheets):
            z.writestr(f'xl/worksheets/sheet{i + 1}.xml', xml)
    return buffer.getvalue()


def _table(rows, columns):
    data = [columns] + [[_value(row.get(c)) for c in columns] for row in rows]
    widths = [max(10, min(45, len(str(c)) + 4)) for c in columns]
    return _sheet_xml(data, widths, freeze_header=True, row_styles={0: STYLE_HEADER})


def _value(value):
    if hasattr(value, 'item') and not isinstance(value, (str, bytes)):  # numpy numbers -> Python numbers
        value = value.item()
    if isinstance(value, datetime.datetime):
        return value.replace(microsecond=(value.microsecond // 1000) * 1000)
    return value


# ---------------------------------------------------------------- export

def _checksum(events):
    payload = json.dumps(events, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def build_export():
    """Return (file bytes, file name, KPI row) of the stopped round, or None if the round is not stopped."""
    events, start, stop, cutoff = load_events()
    if start is None or stop is None:
        return None
    result = compute_round(events, start, stop, cutoff)
    info = round_info()
    checksum = _checksum(events)
    export_id = checksum[:8]
    round_name = info.get('Round') or result['kpi']['Round']

    # new KPIs are appended at the end, so rows of older exports keep the same column positions
    kpi_row = {'Export ID': export_id, 'Session date': info.get('Session date'),
               **result['kpi'], 'Round': round_name, 'Events': len(events), 'Checksum (SHA-256)': checksum,
               'App version': APP_VERSION, 'KPI definitions version': KPI_VERSION, **result['kpi_new']}

    info_rows = [['UC Factory Lab – round results (frozen at Stop game)'], []]
    for key in ('Export ID', 'Session date', 'Round', 'Game start', 'Game stop', 'Duration (min)', 'Events',
                'Checksum (SHA-256)', 'App version', 'KPI definitions version'):
        info_rows.append([key, _value(kpi_row.get(key))])
    info_rows.append(['Stored value of the game phase', info.get('Phase value')])
    info_rows.append(['File generated at', datetime.datetime.now().replace(microsecond=0)])
    info_rows.append([])
    info_rows.append(['KPI definitions'])
    definitions_title = len(info_rows) - 1
    info_rows += [[name, text] for name, text in DEFINITIONS]
    info_xml = _sheet_xml(info_rows, [32, 110], freeze_header=False,
                          row_styles={0: STYLE_TITLE, definitions_title: STYLE_BOLD})

    event_rows = [{'Time': e['ts'], 'Event': e['event'], 'Round': ROUND_NAMES.get(e.get('phase'), e.get('phase')),
                   'Unit': e.get('unit'), 'Order line': e.get('order_line'), 'Customer order': e.get('customer_order'),
                   'Number': e.get('number'), 'Station': e.get('station'), 'Model': e.get('model'),
                   'Quantity': e.get('quantity'), 'Due': (e.get('details') or {}).get('due'),
                   'Details': {k: v for k, v in (e.get('details') or {}).items() if k != 'due'} or None}
                  for e in events]

    sheets = [
        ('Info', info_xml),
        ('KPI', _table([kpi_row], list(kpi_row.keys()))),
        ('Orders', _table(result['orders'], [
            'Order', 'Model', 'Cylinders', 'Arrival', 'Released', 'Due', 'Delivered', 'Lines dispatched',
            'Lead time from arrival (min)', 'Lead time from release (min)', 'Lateness (min)', 'On time',
            'Due within round'])),
        ('Units', _table(result['units'], [
            'Unit', 'Model', 'Cylinders', 'Released', 'Picking start', 'Picking finish', 'WS1.1 start',
            'WS1.1 finish', 'WS1.2 start', 'WS1.2 finish', 'WS2 start', 'WS2 finish', 'First QC decision',
            'First QC result', 'Approved', 'Dispatched', 'Wait before WS1 (s)', 'Wait before WS1.2 (s)',
            'Wait before WS2 (s)', 'Wait before QC (s)'])),
        ('CycleTimes', _table(result['cycles'], [
            'Station', 'Unit', 'Model', 'Cylinders', 'Start', 'Finish', 'Cycle time per order (s)',
            'Cycle time per cylinder (s)', 'Rework'])),
        ('Quality', _table(result['quality'], [
            'Time', 'Unit', 'Order line', 'Model', 'Cylinders', 'Decision', 'First pass', 'Defective cylinders',
            'Error station'])),
        ('Events', _table(event_rows, [
            'Time', 'Event', 'Round', 'Unit', 'Order line', 'Customer order', 'Number', 'Station', 'Model',
            'Quantity', 'Due', 'Details'])),
    ]
    file_name = (f"FactoryLab_{info.get('Session date')}_{start.strftime('%H%M')}_"
                 f"{str(round_name or 'Round').replace(' ', '')}_{export_id}.xlsx")
    return _write_xlsx(sheets), file_name, kpi_row
