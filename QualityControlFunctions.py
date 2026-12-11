import pandas as pd
import streamlit as st
from pymongo import MongoClient
from streamlit_autorefresh import st_autorefresh
from AssemblyFlowFunctions import send_back_for_rework
from KPIFunctions import log_event

client = MongoClient("mongodb://localhost:27017/")
db = client['local']
collection3 = db['qualityOrders']
collection4 = db['qualityApproved']
collection5 = db['qualityDisapproved']

collection6 = db['expeditionOrders']
collection18 = db['GamePhaseConfig']
collection21 = db['AssemblyOrders']
collection22 = db['AssemblyOrdersProcess']
collection_rework = db['qualityReworkTracking']


def find_quality_rows():
    data_quality_list = collection3.find({}, {'_id': 0, 'Number': 1, 'Order Line': 1,
                                              'Reference': 1, 'Delivery date': 1, 'Description': 1, 'Model': 1,
                                              'Quantity': 1, 'Color': 1, 'Dimensions': 1})

    return data_quality_list


def delete_quality_order(db, order):
    collection3.delete_one({'Number': order['Number'], 'Order Line': order['Order Line']})


def get_game_phase():
    document = collection18.find_one()
    if document:
        return document.get('Game Phase', 'Game 1')
    return 'Game 1'


def get_disapproval_count(order_line):
    record = collection_rework.find_one({'Order Line': order_line})
    if record:
        return record.get('disapproval_count', 0)
    return 0


def increment_disapproval_count(order_line):
    collection_rework.update_one(
        {'Order Line': order_line},
        {'$inc': {'disapproval_count': 1}},
        upsert=True
    )


def clear_rework_tracking(order_line):
    collection_rework.delete_one({'Order Line': order_line})


def send_to_assembly(order_data):
    collection21.insert_one({
        'Order Number': order_data['Number'],
        'Order Line': order_data['Order Line'],
        'Quantity': order_data['Quantity'],
        'Model': order_data['Model'],
        'priority': 0
    })
    collection22.insert_one({
        'Number': order_data['Number'],
        'Order Line': order_data['Order Line'],
        'Reference': order_data['Reference'],
        'Delivery date': order_data['Delivery date'],
        'Description': order_data['Description'],
        'Model': order_data['Model'],
        'Quantity': order_data['Quantity'],
        'Color': order_data['Color'],
        'Dimensions': order_data['Dimensions']
    })


def approved_quality_order(db, order_number):
    disapproval_count = get_disapproval_count(order_number['Order Line'])
    log_event('qc_approve', unit=order_number['Order Line'], order_line=order_number['Order Line'],
              number=order_number['Number'], model=order_number['Model'], quantity=order_number['Quantity'],
              station='Quality', details={'first_pass': disapproval_count == 0,
                                          'previous_disapprovals': disapproval_count})

    if disapproval_count == 0:
        collection4.insert_one({'Number': order_number['Number'], 'Order Line': order_number['Order Line'],
                                'Reference': order_number['Reference'], 'Delivery date': order_number['Delivery date'],
                                'Description': order_number['Description'], 'Model': order_number['Model'],
                                'Quantity': order_number['Quantity'], 'Color': order_number['Color'],
                                'Dimensions': order_number['Dimensions']})

    collection6.insert_one({'Number': order_number['Number'], 'Order Line': order_number['Order Line'],
                            'Reference': order_number['Reference'], 'Delivery date': order_number['Delivery date'],
                            'Description': order_number['Description'], 'Model': order_number['Model'],
                            'Quantity': order_number['Quantity'], 'Color': order_number['Color'],
                            'Dimensions': order_number['Dimensions']})

    if disapproval_count > 0:
        clear_rework_tracking(order_number['Order Line'])


def disapproved_quality_order(db, order_number, game_phase, error_station=None, defective_qty=None):
    # Round 1/2: the inspector enters how many cylinders of the order are defective (Round 3: always 1).
    quantity = int(order_number.get('Quantity') or 1)
    defective_qty = max(1, min(quantity, int(defective_qty))) if defective_qty else quantity
    collection5.insert_one({'Number': order_number['Number'], 'Order Line': order_number['Order Line'],
                            'Reference': order_number['Reference'], 'Delivery date': order_number['Delivery date'],
                            'Description': order_number['Description'], 'Model': order_number['Model'],
                            'Quantity': order_number['Quantity'], 'Color': order_number['Color'],
                            'Dimensions': order_number['Dimensions'], 'Defective quantity': defective_qty})

    log_event('qc_disapprove', unit=order_number['Order Line'], order_line=order_number['Order Line'],
              number=order_number['Number'], model=order_number['Model'], quantity=order_number['Quantity'],
              station='Quality', details={'error_station': error_station, 'defective_qty': defective_qty})
    increment_disapproval_count(order_number['Order Line'])

    if game_phase == "Game 2":
        # Round 3: back to the station that made the error (WS1.1, WS1.2 or WS2), front of its queue.
        send_back_for_rework(order_number, error_station or 'WS1.1')


def quality_checks():
    quality_rows = find_quality_rows()

    rows_df = pd.DataFrame(list(quality_rows))

    if 'Quantity' in rows_df.columns:
        columns = ['Number', 'Order Line', 'Reference', 'Quantity', 'Delivery date', 'Model',
                   'Description', 'Color', 'Dimensions']
        rows_df = rows_df.reindex(columns=columns)

        column_order = ['Number', 'Order Line', 'Delivery date',
                        'Quantity', 'Model', 'Reference', 'Description', 'Color', 'Dimensions']
        rows_df = rows_df[column_order]

    data_groups = [list(rows_df.iloc[i:i + 2].to_dict(orient='records')) for i in range(0, len(rows_df), 2)]

    for group in data_groups:
        columns = st.columns(2)
        for index, quality_order in enumerate(group):

            with ((columns[index])):
                rework_count = get_disapproval_count(quality_order['Order Line'])

                st.markdown(
                    f"<div style='text-align: center; "
                    f"color: rgb(49, 51, 63); "
                    f"font-size: 14px; "
                    f"font-weight: bold; "
                    f"background-color: #F0F2F6; "
                    f"padding: 10px; "
                    f"border-radius: 10px; "
                    f"margin-top: 50px; "
                    f"margin-bottom: 10px;'>"
                    f"Details - Number {quality_order['Order Line']}</div>",
                    unsafe_allow_html=True)

                if rework_count > 0:
                    st.warning(f"⚠️ Rework inspection (previously disapproved {rework_count} time(s))")

                data = []

                for key, value in quality_order.items():
                    formatted_key = key.capitalize()
                    data.append({'Attribute': formatted_key, 'Value': value})

                data_frame = pd.DataFrame(data)

                st.dataframe(data_frame, hide_index=True, use_container_width=True)
                c1, c2 = st.columns(2)

                with c1:
                    if f"button_approve{quality_order['Order Line']}" in st.session_state and st.session_state[f"button_approve{quality_order['Order Line']}"] is True:

                        st.session_state.running = True
                    else:
                        st.session_state.running = False
                    approve = st.button('Approve', key=f"button_approve{quality_order['Order Line']}",
                                        use_container_width=True)
                    st.markdown(
                        """
                        <style>
                            .st-emotion-cache-1jwswwm.ef3psqc12 {
                                display: flex;
                                -webkit-box-align: center;
                                align-items: center;
                                -webkit-box-pack: center;
                                justify-content: center;
                                font-weight: 400;
                                padding: 0.25rem 0.75rem;
                                border-radius: 0.5rem;
                                min-height: 38.4px;
                                margin: 0px;
                                line-height: 1.6;
                                color: rgb(255, 255, 255);
                                width: 164px;
                                user-select: none;
                                background-color: rgb(51, 115, 87);
                                border: 1px solid rgb(51, 115, 87);
                                color: rgb(255, 255, 255)
                            }

                            .st-emotion-cache-1jwswwm.ef3psqc12:hover {
                                border: 1px solid rgb(51, 115, 87);
                                background-color: rgb(255, 255, 255);
                                color: rgb(51, 115, 87)
                            }

                            .st-emotion-cache-1jwswwm.ef3psqc12:focus {
                                border: 1px solid rgb(51, 115, 87);
                                background-color: rgb(255, 255, 255);
                                color: rgb(51, 115, 87)
                            }

                            .st-emotion-cache-1jwswwm.ef3psqc12:selected {
                                border: 1px solid rgb(51, 115, 87);
                                background-color: rgb(255, 255, 255);
                                color: rgb(51, 115, 87)
                            }

                            .st-emotion-cache-1jwswwm.ef3psqc12:active {
                                border: 1px solid rgb(51, 115, 87);
                                background-color: rgb(51, 115, 87);
                                color: rgb(255, 255, 255)
                            }   


                        </style>
                    """,
                        unsafe_allow_html=True)

                    if approve:
                        approved_quality_order(db, quality_order)
                        delete_quality_order(db, quality_order)

                        st.toast(f"Order number {quality_order['Order Line']} has been approved", icon='✔️')
                        st_autorefresh(limit=2, key=f"approve{quality_order['Number']}_{quality_order['Order Line']}")

                with c2:
                    if f"button_disapprove{quality_order['Order Line']}" in st.session_state and st.session_state[f"button_disapprove{quality_order['Order Line']}"] is True:
                        st.session_state.running = True
                    else:
                        st.session_state.running = False

                    error_station = None
                    defective_qty = None
                    if get_game_phase() == "Game 2":
                        # Round 3: the cylinder goes back to the station that made the error.
                        error_station = st.radio("Error made at", options=['WS1.1', 'WS1.2', 'WS2'], index=None,
                                                 horizontal=True,
                                                 key=f"error_station{quality_order['Order Line']}")

                    else:
                        # Round 1 and 2: a unit is a whole order - enter how many cylinders are defective.
                        order_qty = int(quality_order.get('Quantity') or 1)
                        defective_qty = st.number_input("Defective cylinders", min_value=1, max_value=order_qty,
                                                        value=None, step=1,
                                                        key=f"defective_qty{quality_order['Order Line']}",
                                                        placeholder=f"1–{order_qty}")

                    disapprove = st.button('Disapprove', key=f"button_disapprove{quality_order['Order Line']}",
                                           disabled=st.session_state.running or (
                                               error_station is None if get_game_phase() == "Game 2"
                                               else defective_qty is None))
                    st.markdown(
                        """
                        <style>
                            .st-emotion-cache-wk66hx.ef3psqc12 {
                                display: flex;
                                -webkit-box-align: center;
                                align-items: center;
                                -webkit-box-pack: center;
                                justify-content: center;
                                font-weight: 400;
                                padding: 0.25rem 0.75rem;
                                border-radius: 0.5rem;
                                min-height: 38.4px;
                                margin: 0px;
                                line-height: 1.6;
                                color: rgb(255, 255, 255);
                                width: 164px;
                                user-select: none;
                                background-color: rgb(135, 61, 72);
                                border: 1px solid rgb(135, 61, 72);
                                color: rgb(255, 255, 255)
                            }

                            .st-emotion-cache-wk66hx.ef3psqc12:hover {
                                border: 1px solid rgb(135, 61, 72);
                                background-color: rgb(255, 255, 255);
                                color: rgb(135, 61, 72)
                            }

                            .st-emotion-cache-wk66hx.ef3psqc12:focus {
                                border: 1px solid rgb(135, 61, 72);
                                background-color: rgb(255, 255, 255);
                                color: rgb(135, 61, 72)
                            }

                            .st-emotion-cache-wk66hx.ef3psqc12:selected {
                                border: 1px solid rgb(135, 61, 72);
                                background-color: rgb(255, 255, 255);
                                color: rgb(135, 61, 72)
                            }

                            .st-emotion-cache-wk66hx.ef3psqc12:active {
                                border: 1px solid rgb(135, 61, 72);
                                background-color: rgb(135, 61, 72);
                                color: rgb(255, 255, 255)
                            }   


                        </style>
                    """,
                        unsafe_allow_html=True)

                    if disapprove:
                        game_phase = get_game_phase()
                        disapproved_quality_order(db, quality_order, game_phase, error_station, defective_qty)

                        if game_phase == "Game 2":
                            delete_quality_order(db, quality_order)
                            st.toast(f"Order number {quality_order['Order Line']} has been disapproved — sent back to {error_station}", icon='✖️')
                        else:
                            st.toast(f"Order number {quality_order['Order Line']} has been disapproved — "
                                     f"{defective_qty} defective, awaiting rework", icon='✖️')

                        current_count = get_disapproval_count(quality_order['Order Line'])
                        st_autorefresh(limit=2, key=f"disapprove{quality_order['Number']}_{current_count}")
