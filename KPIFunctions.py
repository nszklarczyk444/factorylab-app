"""Event log of the current round and the KPIs calculated from it.

Every relevant click is stored with its exact time in the MongoDB collection 'EventLog'.
The log only holds the current round: "Start game" and "Clear game" delete it (no archive).

All KPIs are calculated from the events up to the moment "Stop game" was clicked (the cutoff).
Clicks after Stop do not change the results, so the Production trajectory page and the Excel
export always show the frozen result of the round. Before Stop the cutoff is "now".

Units: in Round 1 and 2 a unit is a whole order (e.g. '4'), in Round 3 one cylinder = one order
line (e.g. '4.2'). Times are the local time of the server.
"""
import csv
import datetime
import statistics
from pathlib import Path

import pandas as pd
import streamlit as st
from pymongo import MongoClient

KPI_VERSION = "1.2"  # 1.1: Round 1 without delivery click; 1.2: WS1.1/WS1.2 split, defective cylinders
APP_VERSION = "2026-12-03"

client = MongoClient("mongodb://localhost:27017/")
db = client['local']
event_log = db['EventLog']
game_state = db['GameStartStop']
collection18 = db['GamePhaseConfig']

ROUND_NAMES = {"Round 1": "Round 1", "Game 1": "Round 2", "Game 2": "Round 3"}
EVENT_COLLECTIONS = ['EventLog']


# ---------------------------------------------------------------- recording

def customer_order_of(order_line):
    """'4.1' and '4.3' belong to customer order '4' (the 'number' column of client_orders.csv)."""
    return str(order_line).split('.')[0]


def _phase():
    document = collection18.find_one()
    return document.get('Game Phase') if document else None


def log_event(event, unit=None, order_line=None, station=None, quantity=None, model=None,
              number=None, details=None, ts=None):
    """Append one event. Never raises: logging must not break the production flow."""
    try:
        document = {
            'ts': ts or datetime.datetime.now(), 'event': event, 'phase': _phase(),
            'unit': None if unit is None else str(unit),
            'order_line': None if order_line is None else str(order_line),
            'customer_order': customer_order_of(order_line) if order_line is not None
            else (customer_order_of(unit) if unit is not None else None),
            'number': number, 'station': station, 'model': model,
            'quantity': int(quantity) if quantity not in (None, '') else None,
            'details': details or {},
        }
        event_log.insert_one(document)
    except Exception as error:  # noqa: BLE001
        print(f"EventLog: could not store event {event}: {error}")


def start_round():
    """Called by "Start game": a new event log for the new round."""
    now = datetime.datetime.now()
    event_log.drop()
    game_state.update_one({}, {'$set': {'Session date': now.strftime('%Y-%m-%d'),
                                        'Start Time': now, 'Stop Time': None}}, upsert=True)
    log_event('game_start', details={'round': ROUND_NAMES.get(_phase(), _phase())}, ts=now)


def stop_round():
    """Called by "Stop game": the results are frozen at this moment (only the first Stop counts)."""
    start, stop = round_state()
    if start is None or stop is not None:
        return
    now = datetime.datetime.now()
    game_state.update_one({}, {'$set': {'Stop Time': now}}, upsert=True)
    log_event('game_stop', ts=now)


def clear_round():
    event_log.drop()
    game_state.update_one({}, {'$set': {'Start Time': None, 'Stop Time': None}}, upsert=True)


def round_state():
    """(start, stop) of the current round; stop is None while the round is running."""
    starts = list(event_log.find({'event': 'game_start'}).sort('ts', -1).limit(1))
    if not starts:
        return None, None
    start = starts[0]['ts']
    stops = list(event_log.find({'event': 'game_stop', 'ts': {'$gte': start}}).sort('ts', 1).limit(1))
    return start, (stops[0]['ts'] if stops else None)


def round_info():
    """Session date and round of the current round (from the game_start event)."""
    starts = list(event_log.find({'event': 'game_start'}).sort('ts', -1).limit(1))
    if not starts:
        return {}
    e = starts[0]
    return {'Session date': e['ts'].strftime('%Y-%m-%d'), 'Round': e['details'].get('round'),
            'Phase value': e.get('phase')}


def record_order_arrival(order, round_start, arrival_time=None):
    """OrderThread: exact arrival time and exact due time (round start + due_time of client_orders.csv)."""
    try:
        customer_order = customer_order_of(order.order_line)
        with Path('client_orders.csv').resolve().open(mode='r') as file:
            row = {r['number']: r for r in csv.DictReader(file)}.get(customer_order)
        due = round_start + datetime.timedelta(seconds=int(row['due_time'])) if row else None
        log_event('order_arrival', unit=order.order_line, order_line=order.order_line, number=order.number,
                  model=order.model, quantity=order.quantity, ts=arrival_time,
                  details={'due': due, 'order_quantity': int(row['quantity']) if row else None})
    except Exception as error:  # noqa: BLE001
        print(f"EventLog: arrival not stored: {error}")


# ---------------------------------------------------------------- calculation

def load_events(cutoff=None):
    """Events of the current round up to the cutoff (default: Stop game, or now while running)."""
    start, stop = round_state()
    cutoff = cutoff or stop or datetime.datetime.now()
    query = {'ts': {'$lte': cutoff}}
    if start:
        query['ts']['$gte'] = start
    events = list(event_log.find(query, {'_id': 0}).sort([('ts', 1)]))
    return events, start, stop, cutoff


def _mean(values):
    values = [v for v in values if v is not None]
    return statistics.mean(values) if values else None


def _median(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def _std(values):
    values = [v for v in values if v is not None]
    return statistics.stdev(values) if len(values) > 1 else None


def _minutes(a, b):
    return (b - a).total_seconds() / 60 if a and b else None


def _seconds(a, b):
    return (b - a).total_seconds() if a and b else None


def _unit_of_line(order_line, phase):
    return str(order_line) if phase == 'Game 2' else customer_order_of(order_line)


def compute_round(events, start, stop, cutoff):
    """All tables and KPIs of the round, calculated from the events only."""
    phase = next((e['phase'] for e in events if e['event'] == 'game_start'), None) or \
        next((e['phase'] for e in events if e.get('phase')), None)
    end = stop or cutoff

    # ---- customer orders and their order lines
    lines = {}
    for e in events:
        line = e.get('order_line')
        if e['event'] == 'order_arrival':
            lines[line] = {'order_line': line, 'customer_order': e['customer_order'], 'model': e['model'],
                           'quantity': e['quantity'] or 0, 'arrival': e['ts'], 'due': e['details'].get('due'),
                           'order_quantity': e['details'].get('order_quantity'), 'release': None, 'dispatch': None}
        elif e['event'] == 'order_release' and line in lines and lines[line]['release'] is None:
            lines[line]['release'] = e['ts']
        elif e['event'] == 'dispatch' and line in lines:
            lines[line]['dispatch'] = e['ts']

    orders = {}
    for line in lines.values():
        orders.setdefault(line['customer_order'], []).append(line)
    order_rows = []
    for number in sorted(orders, key=lambda n: (0, int(n)) if str(n).isdigit() else (1, str(n))):
        ls = orders[number]
        due = ls[0]['due']
        arrival = min(l['arrival'] for l in ls)
        releases = [l['release'] for l in ls if l['release']]
        dispatches = [l['dispatch'] for l in ls if l['dispatch']]
        delivered = max(dispatches) if len(dispatches) == len(ls) else None
        cylinders = ls[0]['order_quantity'] or sum(l['quantity'] for l in ls)
        order_rows.append({
            'Order': number, 'Model': ls[0]['model'], 'Cylinders': cylinders,
            'Arrival': arrival, 'Released': min(releases) if releases else None, 'Due': due,
            'Delivered': delivered, 'Lines dispatched': f"{len(dispatches)}/{len(ls)}",
            'Lead time from arrival (min)': _minutes(arrival, delivered),
            'Lead time from release (min)': _minutes(min(releases), delivered) if releases and delivered else None,
            'Lateness (min)': _minutes(due, delivered) if due and delivered else None,
            'On time': None if delivered is None or due is None else delivered <= due,
            'Due within round': bool(due and start and start <= due <= end),
        })

    delivered_rows = [r for r in order_rows if r['Delivered'] is not None]
    on_time = [r for r in delivered_rows if r['On time']]
    due_rows = [r for r in order_rows if r['Due within round']]
    due_on_time = [r for r in due_rows if r['On time']]

    # ---- units: flow through logistics, WS1, (transport), WS2 and quality
    units = {}

    def unit(u):
        return units.setdefault(str(u), {'Unit': str(u), 'Model': None, 'Cylinders': None})

    cycle_rows, quality_rows = [], []
    for e in events:
        ev, u = e['event'], e.get('unit')
        if ev == 'order_release':
            d = unit(_unit_of_line(e['order_line'], phase))
            d.setdefault('Released', e['ts'])
            d['Model'] = e['model']
            d['Cylinders'] = e['quantity'] if phase == 'Game 2' else (d['Cylinders'] or 0) + (e['quantity'] or 0)
        elif ev in ('picking_start', 'picking_finish'):
            unit(u).setdefault('Picking start' if ev == 'picking_start' else 'Picking finish', e['ts'])
        elif ev == 'ws_start' and not e['details'].get('rework'):
            unit(u).setdefault(f"{e['station']} start", e['ts'])
        elif ev == 'ws_finish':
            det = e['details']
            if not det.get('rework'):
                unit(u).setdefault(f"{e['station']} finish", e['ts'])
            qty = e['quantity'] or 1
            cycle_rows.append({'Station': e['station'], 'Unit': u, 'Model': e['model'], 'Cylinders': qty,
                               'Start': det.get('start'), 'Finish': e['ts'],
                               'Cycle time per order (s)': det.get('duration_s'),
                               'Cycle time per cylinder (s)': round((det.get('duration_s') or 0) / qty, 1),
                               'Rework': bool(det.get('rework'))})
        elif ev == 'transport':
            unit(u).setdefault('Transport WS1->WS2', e['ts'])
        elif ev in ('qc_approve', 'qc_disapprove'):
            d = unit(_unit_of_line(e['order_line'], phase))
            d.setdefault('First QC decision', e['ts'])
            d.setdefault('First QC result', 'approved' if ev == 'qc_approve' else 'disapproved')
            if ev == 'qc_approve':
                d['Approved'] = e['ts']
            quality_rows.append({'Time': e['ts'], 'Unit': d['Unit'], 'Order line': e['order_line'],
                                 'Model': e['model'], 'Cylinders': e['quantity'],
                                 'Decision': 'approved' if ev == 'qc_approve' else 'disapproved',
                                 'First pass': bool(e['details'].get('first_pass')) if ev == 'qc_approve' else False,
                                 'Defective cylinders': 0 if ev == 'qc_approve'
                                 else (e['details'].get('defective_qty') or e['quantity'] or 0),
                                 'Error station': e['details'].get('error_station')})
        elif ev == 'dispatch':
            unit(_unit_of_line(e['order_line'], phase))['Dispatched'] = e['ts']

    unit_rows = []
    for d in units.values():
        # 'WS1 ...' and 'Transport ...' only exist in data recorded before the WS1.1/WS1.2 split
        before_ws2 = d.get('Transport WS1->WS2') or d.get('WS1.2 finish') or d.get('WS1 finish')
        d['Wait before WS1 (s)'] = _seconds(d.get('Picking finish'), d.get('WS1.1 start') or d.get('WS1 start'))
        d['Wait before WS1.2 (s)'] = _seconds(d.get('WS1.1 finish'), d.get('WS1.2 start'))
        d['Wait before WS2 (s)'] = _seconds(before_ws2, d.get('WS2 start'))
        d['Wait before QC (s)'] = _seconds(d.get('WS2 finish'), d.get('First QC decision'))
        unit_rows.append(d)
    unit_rows.sort(key=lambda d: (d.get('Released') or datetime.datetime.max, d['Unit']))

    # ---- cycle time (rework visits are listed but not averaged)
    def station_stats(station):
        normal = [r for r in cycle_rows if r['Station'] == station and not r['Rework']]
        per_cyl = [r['Cycle time per cylinder (s)'] for r in normal]
        total_cyl = sum(r['Cylinders'] for r in normal)
        return {'orders': len(normal),
                'avg_per_order': _mean([r['Cycle time per order (s)'] for r in normal]),
                'avg_per_cylinder': sum(r['Cycle time per order (s)'] or 0 for r in normal) / total_cyl
                if total_cyl else None,
                'median_per_cylinder': _median(per_cyl), 'std_per_cylinder': _std(per_cyl)}

    ws11, ws12, ws2 = station_stats('WS1.1'), station_stats('WS1.2'), station_stats('WS2')

    def ws1_total():
        """WS1 as a whole = WS1.1 + WS1.2 time of the same unit (comparable with data before the split)."""
        parts = {}
        for r in cycle_rows:
            if r['Rework'] or r['Station'] not in ('WS1', 'WS1.1', 'WS1.2'):
                continue
            p = parts.setdefault(r['Unit'], {'cylinders': r['Cylinders']})
            p[r['Station']] = r['Cycle time per order (s)'] or 0
        totals = []
        for p in parts.values():
            if 'WS1' in p:
                totals.append((p['WS1'], p['cylinders']))
            elif 'WS1.1' in p and 'WS1.2' in p:
                totals.append((p['WS1.1'] + p['WS1.2'], p['cylinders']))
        per_cyl = [t / c for t, c in totals if c]
        cyl = sum(c for _, c in totals)
        return {'orders': len(totals), 'avg_per_order': _mean([t for t, _ in totals]),
                'avg_per_cylinder': sum(t for t, _ in totals) / cyl if cyl else None,
                'median_per_cylinder': _median(per_cyl), 'std_per_cylinder': _std(per_cyl)}

    ws1 = ws1_total()

    # ---- quality (cylinders); a unit's first decision decides first pass
    first_decision = {}
    for r in quality_rows:
        first_decision.setdefault(r['Order line'], r)
    inspected = sum(r['Cylinders'] or 0 for r in first_decision.values())
    # first pass = cylinders without defect at their first inspection (Round 1/2: order quantity - defective)
    first_pass = sum((r['Cylinders'] or 0) - (r['Defective cylinders'] or 0) for r in first_decision.values())
    defective_first = sum(r['Defective cylinders'] or 0 for r in first_decision.values())
    accepted = sum(r['Cylinders'] or 0 for r in quality_rows if r['Decision'] == 'approved')
    disapprovals = [r for r in quality_rows if r['Decision'] == 'disapproved']

    # ---- WIP: cylinders released and not yet dispatched, time-weighted between start and end
    steps = []
    for e in events:
        if e['event'] == 'order_release':
            steps.append((e['ts'], e['quantity'] or 0))
        elif e['event'] == 'dispatch':
            steps.append((e['ts'], -(e['quantity'] or 0)))
    wip, wip_max, area, last = 0, 0, 0.0, start
    for ts, delta in sorted(steps, key=lambda s: s[0]):
        if last is None:
            last = ts
        elif ts > last:
            area += wip * (ts - last).total_seconds()
            last = ts
        wip += delta
        wip_max = max(wip_max, wip)
    if last is not None and end > last:
        area += wip * (end - last).total_seconds()
    duration_s = (end - start).total_seconds() if start else None

    cylinders_ordered = sum(r['Cylinders'] or 0 for r in order_rows)
    dispatched_cyl = sum(e['quantity'] or 0 for e in events if e['event'] == 'dispatch')
    lt_arrival = [r['Lead time from arrival (min)'] for r in delivered_rows]
    kpi = {
        'Round': ROUND_NAMES.get(phase, phase), 'Game start': start, 'Game stop': stop,
        'Duration (min)': duration_s / 60 if duration_s else None,
        'Orders arrived': len(order_rows), 'Orders delivered': len(delivered_rows), 'Orders on time': len(on_time),
        'Orders late': len(delivered_rows) - len(on_time), 'Orders open': len(order_rows) - len(delivered_rows),
        'Orders due in round': len(due_rows),
        'OTD delivered (%)': len(on_time) / len(delivered_rows) * 100 if delivered_rows else None,
        'OTD due in round (%)': len(due_on_time) / len(due_rows) * 100 if due_rows else None,
        'Cylinders ordered': cylinders_ordered, 'Cylinders dispatched': dispatched_cyl,
        'LT arrival avg (min)': _mean(lt_arrival), 'LT arrival median (min)': _median(lt_arrival),
        'LT arrival min (min)': min(lt_arrival, default=None), 'LT arrival max (min)': max(lt_arrival, default=None),
        'LT release avg (min)': _mean([r['Lead time from release (min)'] for r in delivered_rows]),
        'Lateness avg (min)': _mean([r['Lateness (min)'] for r in delivered_rows]),
        'WS1 CT per order avg (s)': ws1['avg_per_order'], 'WS1 CT per cylinder avg (s)': ws1['avg_per_cylinder'],
        'WS1 CT per cylinder median (s)': ws1['median_per_cylinder'],
        'WS1 CT per cylinder std (s)': ws1['std_per_cylinder'], 'WS1 orders finished': ws1['orders'],
        'WS2 CT per order avg (s)': ws2['avg_per_order'], 'WS2 CT per cylinder avg (s)': ws2['avg_per_cylinder'],
        'WS2 CT per cylinder median (s)': ws2['median_per_cylinder'],
        'WS2 CT per cylinder std (s)': ws2['std_per_cylinder'], 'WS2 orders finished': ws2['orders'],
        'Takt (s)': duration_s / cylinders_ordered if duration_s and cylinders_ordered else None,
        'Accepted cylinders': accepted, 'Inspected cylinders': inspected, 'First-pass cylinders': first_pass,
        'FPY (%)': first_pass / inspected * 100 if inspected else None,
        'Disapprovals': len(disapprovals),
        'Rework WS1': sum(1 for r in disapprovals if r['Error station'] in ('WS1', 'WS1.1', 'WS1.2')),
        'Rework WS2': sum(1 for r in disapprovals if r['Error station'] == 'WS2'),
        'WIP avg (cylinders)': area / duration_s if duration_s else None, 'WIP max (cylinders)': wip_max,
        'Throughput (cylinders)': dispatched_cyl,
        'Wait before WS1 avg (s)': _mean([d['Wait before WS1 (s)'] for d in unit_rows]),
        'Wait before WS2 avg (s)': _mean([d['Wait before WS2 (s)'] for d in unit_rows]),
        'Wait before QC avg (s)': _mean([d['Wait before QC (s)'] for d in unit_rows]),
    }
    # KPIs added in definitions version 1.2 (kept separate so they are appended at the end of the export row)
    kpi_new = {}
    for name, stats in (('WS1.1', ws11), ('WS1.2', ws12)):
        kpi_new.update({f'{name} CT per order avg (s)': stats['avg_per_order'],
                        f'{name} CT per cylinder avg (s)': stats['avg_per_cylinder'],
                        f'{name} CT per cylinder median (s)': stats['median_per_cylinder'],
                        f'{name} CT per cylinder std (s)': stats['std_per_cylinder'],
                        f'{name} orders finished': stats['orders']})
    kpi_new.update({
        'Wait before WS1.2 avg (s)': _mean([d['Wait before WS1.2 (s)'] for d in unit_rows]),
        'Defective cylinders (first inspection)': defective_first,
        'Defective cylinders (all inspections)': sum(r['Defective cylinders'] or 0 for r in disapprovals),
        'Defect rate (%)': defective_first / inspected * 100 if inspected else None,
        'Rework WS1.1': sum(1 for r in disapprovals if r['Error station'] in ('WS1', 'WS1.1')),
        'Rework WS1.2': sum(1 for r in disapprovals if r['Error station'] == 'WS1.2'),
    })
    return {'kpi': kpi, 'kpi_new': kpi_new, 'orders': order_rows, 'units': unit_rows, 'cycles': cycle_rows,
            'quality': quality_rows, 'phase': phase}


def current_round_results():
    events, start, stop, cutoff = load_events()
    return events, compute_round(events, start, stop, cutoff)


# ---------------------------------------------------------------- page

def _fmt(value, unit='', digits=1):
    return '-' if value is None else f"{value:.{digits}f}{unit}"


def _clock(moment):
    return moment.strftime('%H:%M:%S') if isinstance(moment, datetime.datetime) else '-'


def production_trajectory_page():
    st.title(":grey[Production trajectory]", help='''KPIs of the current round, calculated from the times
    recorded by the app. After **Stop game** the results are frozen at the moment of Stop.''')
    events, result = current_round_results()
    k = {**result['kpi'], **result['kpi_new']}
    if k['Game start'] is None:
        st.caption("The round has not started yet.")
    elif k['Game stop'] is None:
        st.caption(f"Round running since {_clock(k['Game start'])} – live results.")
    else:
        st.caption(f"Round stopped at {_clock(k['Game stop'])} – results frozen at Stop.")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("OTD", _fmt(k['OTD delivered (%)'], ' %'), help="On-time orders ÷ delivered orders × 100%")
    c1.caption(f"{k['Orders on time']} of {k['Orders delivered']} delivered orders on time · "
               f"OTD of orders due in the round: {_fmt(k['OTD due in round (%)'], ' %')}")
    c2.metric("Avg lead time (arrival → dispatch)", _fmt(k['LT arrival avg (min)'], ' min', 2))
    c3.metric("Avg lead time (release → dispatch)", _fmt(k['LT release avg (min)'], ' min', 2))
    c4.metric("Accepted cylinders", k['Accepted cylinders'],
              help="All cylinders approved by Quality Control, including those approved after rework")
    c4.caption(f"FPY: {_fmt(k['FPY (%)'], ' %')} ({k['First-pass cylinders']} of {k['Inspected cylinders']} "
               f"cylinders without defect at first inspection) · defective cylinders: "
               f"{k['Defective cylinders (all inspections)']}")

    st.subheader("Orders – on-time delivery and lead time")
    if result['orders']:
        st.dataframe(pd.DataFrame([{
            'Order': r['Order'], 'Model': r['Model'], 'Cylinders': r['Cylinders'],
            'Arrival': _clock(r['Arrival']), 'Released': _clock(r['Released']), 'Due': _clock(r['Due']),
            'Delivered': _clock(r['Delivered']), 'Dispatched': r['Lines dispatched'],
            'Lead time from arrival (min)': _fmt(r['Lead time from arrival (min)'], digits=2),
            'Lead time from release (min)': _fmt(r['Lead time from release (min)'], digits=2),
            'Lateness (min)': _fmt(r['Lateness (min)'], digits=2),
            'On time': '-' if r['On time'] is None else ('yes' if r['On time'] else 'no'),
        } for r in result['orders']]), hide_index=True, use_container_width=True)
    else:
        st.caption("No customer orders yet.")

    st.subheader("Cycle time per workstation")
    st.markdown(f"**WS1 total (WS1.1 + WS1.2)** – average per order: {_fmt(k['WS1 CT per order avg (s)'], ' s')} · "
                f"average per cylinder: {_fmt(k['WS1 CT per cylinder avg (s)'], ' s')}")
    for station in ('WS1.1', 'WS1.2', 'WS2'):
        st.markdown(f"**{station}** – average per order: {_fmt(k[f'{station} CT per order avg (s)'], ' s')} · "
                    f"average per cylinder: {_fmt(k[f'{station} CT per cylinder avg (s)'], ' s')} · "
                    f"orders finished: {k[f'{station} orders finished']}")
        rows = [dict(r) for r in result['cycles'] if r['Station'] == station]
        if rows:
            for r in rows:
                r['Start'], r['Finish'] = _clock(r['Start']), _clock(r['Finish'])
                r['Rework'] = 'yes' if r['Rework'] else ''
                r.pop('Station')
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        else:
            st.caption(f"No orders finished at {station} yet.")
