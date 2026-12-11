import streamlit as st
import pandas as pd
import numpy as np
import operator
import re

from pymongo import MongoClient
from datetime import datetime
from gekko import GEKKO
from streamlit.components.v1 import html
from ortools.linear_solver import pywraplp

import plotly.graph_objects as go
import plotly.express as px

client = MongoClient("mongodb://localhost:27017/")
db = client['local']
collection = db['ordersCollection']
collection3 = db['qualityOrders']
collection4 = "qualityApproved"
collection5 = "qualityDisapproved"
collection6 = db['expeditionOrders']
collection7 = db['ordersConcluded']
collection8 = db['GenerateOrderTime']
collection9 = db['TimeOrderReleased']
collection11 = db['TimeExpeditionEnd']
collection12 = db['LeadTimeOrders']
collection13 = db['CumulativeOrdersFinished']
collection20 = db['LogisticsOrdersProcess']
collection24 = db['GameStartStop']
collection25 = db['DelayedOrders']
collection26 = db['FlowProcessKPI']
collection18 = db['GamePhaseConfig']


def get_selected_game_phase():
    document = collection18.find_one()
    if document:
        return document.get('Game Phase')
    return None


def kpis_orders():
    orders_concluded = list(collection7.find())
    time_released = list(collection9.find())
    collection9.delete_many({"Order Number": ""})
    time_finished = list(collection11.find())
    count = collection7.count_documents({})
    color: str = ''

    def parse_time(time_str):
        if time_str and isinstance(time_str, str):
            time_str_cleaned = time_str.split(' ')[0]

            if len(time_str_cleaned.split(':')) == 3:
                return datetime.strptime(time_str_cleaned, "%H:%M:%S").time()
            else:
                return datetime.strptime(time_str_cleaned, "%H:%M").time()
        return None

    def extract_time(datetime_dict):
        return datetime.strptime(datetime_dict['Time'], "%H:%M").time()

    def time_to_minutes(time_obj):
        return time_obj.hour * 60 + time_obj.minute + time_obj.second / 60

    data = []
    if count != 0:
        for order in orders_concluded:
            order_number = str(order.get('Number', None))
            order_line = str(order.get('Order Line', None))
            order_delivery_str = order.get('Delivery date', None)

            release_entry = next((r for r in time_released
                                  if r['Order Number'] == order_number and r['Order Line'] == order_line), None)

            if release_entry:
                released_time_dict = release_entry['Released Order Time']
                release_time_str = released_time_dict.get('Time', '')
                release_time = parse_time(release_time_str)
                release_time_display = release_time.strftime("%H:%M") + ' h'
            else:
                release_time = None
                release_time_display = '-'

            finish_entry = next(
                (f for f in time_finished if f['Order Number'] == str(order_number)
                 and f['Order Line'] == str(order_line)), None)

            if finish_entry:
                finish_time_dict = finish_entry['End Expedition Time']
                finish_time_str = finish_time_dict.get('Time', '')
                finish_time = parse_time(finish_time_str)
                finish_time_display = finish_time.strftime("%H:%M") + ' h'
            else:
                finish_time = None
                finish_time_display = 'Waiting'

            order_delivery_time = parse_time(order_delivery_str) if order_delivery_str else None

            if release_time and finish_time:
                leadtime = round(time_to_minutes(finish_time) - time_to_minutes(release_time), 2)
            else:
                leadtime = None

            if finish_time and order_delivery_time:
                delay = round(time_to_minutes(finish_time) - time_to_minutes(order_delivery_time), 2)
            else:
                delay = None

            document = collection26.find({})
            if document:
                flow_process_kpi = delay
                collection26.update_one({}, {'$set': {'Flow delayed orders': flow_process_kpi}}, upsert=True)
            else:
                flow_process_kpi = delay
                collection26.insert_one({'Flow delayed orders': flow_process_kpi})

            data.append({'Number': order_number if order_number else '-',
                         'Order Line': order_line if order_line else '-',
                         'Delivery date': order_delivery_str if order_delivery_str else '-',
                         'Release time': release_time_display,
                         'Finishing time': finish_time_display,
                         'Leadtime': f"{leadtime:.2f} min" if leadtime is not None else '-',
                         'Delay': f"{delay:.2f} min" if delay is not None else '-'})

    else:
        data.append({'Number': '-',
                     'Order Line': '-',
                     'Delivery date': '-',
                     'Release time': '-',
                     'Finishing time': '-',
                     'Leadtime': '-',
                     'Delay': '-'})

    def color_delay(delay):
        delay = float(re.sub(r'[^\d.-]', '', str(delay))) if delay != '-' else None
        if isinstance(delay, float) and delay > 0:
            return 'background-color: rgb(207, 119, 116);'
        elif isinstance(delay, float) and delay <= 0:
            return 'background-color: rgb(153, 148, 119);'
        return 'background-color: rgb(255, 255, 255);'

    df = pd.DataFrame(data)

    styled_df = df.style.applymap(color_delay, subset=['Delay'])
    st.data_editor(styled_df, hide_index=True, disabled=True, use_container_width=True)


def update_timer():
    document = collection24.find_one()
    if document:
        game_mode = document.get('Game Mode')

        start_timer_js = ""
        pause_timer_js = ""
        clear_timer_js = ""

        if game_mode == "Start":
            start_timer_js = """
                    startTimer();
                """

        elif game_mode == "Stop":
            pause_timer_js = """
                    pauseTimer();
                """

        elif game_mode == "Clear":
            clear_timer_js = """
                    resetTimer();
                """

        html_code = f"""
                <style>
                    .st-emotion-cache-wk66hx {{
                        display: inline-flex;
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
                        color: rgb(49, 51, 63);
                        width: auto;
                        user-select: none;
                        background-color: rgb(255, 255, 255);
                        border: 1px solid rgb(49, 51, 63, 0.2);
                    }}
                </style>

                <body>
                    <div style="font-size: 1.4rem; color: #333; font-family: 'Verdana', sans-serif;">
                        <span style="font-weight: bold; color: rgb(85,88,103);">TIMER: </span>
                        <span id="timer" style="font-weight: bold; color: rgb(49, 90, 146);">00:00:00</span>
                    </div>

                    <script>
                        var seconds = 0;
                        var timerInterval;
                        var paused = true;

                        function startTimer() {{
                            if (!paused) return; // If already running, do nothing
                            paused = false;
                            timerInterval = setInterval(function () {{
                                seconds++;
                                updateTimer();
                            }}, 1000);
                        }}

                        function pauseTimer() {{
                            clearInterval(timerInterval);
                            paused = true;
                            document.cookie = 'paused=true; path=/;';
                        }}

                        function resetTimer() {{
                            clearInterval(timerInterval);
                            seconds = 0;
                            paused = true;
                            updateTimer();
                        }}

                        function updateTimer() {{
                            var hours = Math.floor(seconds / 3600).toString().padStart(2, '0');
                            var minutes = Math.floor((seconds % 3600) / 60).toString().padStart(2, '0');
                            var secs = (seconds % 60).toString().padStart(2, '0');
                            var timeString = hours + ':' + minutes + ':' + secs;
                            document.cookie = 'myClock=' + timeString + '; path=/;';
                            document.getElementById("timer").innerHTML = timeString;
                        }}

                        document.addEventListener("DOMContentLoaded", function () {{
                            var cookies = document.cookie.split(';');
                            var isPaused = false;

                            for (var i = 0; i < cookies.length; i++) {{
                                var cookie = cookies[i].trim();
                                if (cookie.startsWith('paused=')) {{
                                    isPaused = cookie.substring('paused='.length, cookie.length) === 'true';
                                }}
                                if (cookie.startsWith('myClock=')) {{
                                    var clockCurrentValue = cookie.substring('myClock='.length, cookie.length);
                                    var timeParts = clockCurrentValue.split(':');
                                    seconds = parseInt(timeParts[0]) * 3600 + parseInt(timeParts[1]) * 60 + parseInt(timeParts[2]);
                                }}
                            }}

                            updateTimer(); // Update the timer display with the current time

                            if (!isPaused) {{
                                startTimer(); // Continue the timer if it wasn't paused
                            }}

                            {start_timer_js}
                            {pause_timer_js}
                            {clear_timer_js}
                        }});
                    </script>
                </body>
            """

        st.components.v1.html(html_code, height=50)


def data_leadtime():
    result = []
    for order_info_9 in collection9.find():
        order_number_9 = order_info_9["Order Line"]

        for order_info_11 in collection11.find():
            order_number_11 = order_info_11["Order Line"]

            if order_number_9 == order_number_11:

                released_order_time = datetime.strptime(
                    order_info_9["Released Order Time"]["Date"] + " " + order_info_9["Released Order Time"]["Time"],
                    "%Y-%m-%d %H:%M:%S"
                )

                end_expedition_time = datetime.strptime(
                    order_info_11["End Expedition Time"]["Date"] + " " + order_info_11["End Expedition Time"]["Time"],
                    "%Y-%m-%d %H:%M:%S"
                )

                lead_time_seconds = ((end_expedition_time - released_order_time).total_seconds())
                lead_time_minutes = max(0, lead_time_seconds / 60)

                result.append({
                    "Order Line": order_number_9,
                    "Released Order Time": {
                        "Date": order_info_9["Released Order Time"]["Date"],
                        "Time": order_info_9["Released Order Time"]["Time"]
                    },
                    "End Expedition Time": {
                        "Date": order_info_11["End Expedition Time"]["Date"],
                        "Time": order_info_11["End Expedition Time"]["Time"]
                    },
                    "Lead Time (min)": lead_time_minutes
                })

                if collection12.count_documents({"Order Line": order_number_9}) == 0:
                    collection12.insert_one({
                        "Order Line": order_number_9,
                        "Released Order Time": {
                            "Date": order_info_9["Released Order Time"]["Date"],
                            "Time": order_info_9["Released Order Time"]["Time"]
                        },
                        "End Expedition Time": {
                            "Date": order_info_11["End Expedition Time"]["Date"],
                            "Time": order_info_11["End Expedition Time"]["Time"]
                        },
                        "Lead Time (min)": lead_time_minutes
                    })

    return result


def get_average_lead_time():
    """Calculate and return the average lead time from all completed orders"""
    result = data_leadtime()
    if result:
        lead_times = [doc["Lead Time (min)"] for doc in result]
        return sum(lead_times) / len(lead_times)
    return None


def find_finished_orders():
    finished_orders = collection7.find({}, {'_id': 0, 'Number': 1, 'Reference': 1, 'Delivery date': 1,
                                            'Time gap': 1, 'Description': 1, 'Model': 1, 'Quantity': 1,
                                            'Color': 1, 'Dimensions': 1})

    finished_orders_list = list(finished_orders)
    return finished_orders_list


def cumulative_finished_orders():
    cumulative_quantities = {
        'Quantity Complex': 0,
        'Quantity Sensor Kit': 0
    }

    finished_orders_list = find_finished_orders()

    existing_orders = set(collection13.distinct("Number"))

    for order in finished_orders_list:
        if order['Model'] == 'Complex':
            cumulative_quantities['Quantity Complex'] += 1
        elif order['Model'] == 'Sensor Kit':
            cumulative_quantities['Quantity Sensor Kit'] += 1

        order_number = order["Number"]
        if order_number in existing_orders:
            # print(f"Order {order_number} already exists in collection13. Skip")
            continue

        coordinates_x_y = (f"{cumulative_quantities['Quantity Complex']}, "
                           f"{cumulative_quantities['Quantity Sensor Kit']}")

        document = {
            "Number": order['Number'],
            "Reference": order['Reference'],
            "Model": order['Model'],
            "Quantity Complex": cumulative_quantities['Quantity Complex'],
            "Quantity Sensor Kit": cumulative_quantities['Quantity Sensor Kit'],
            "Coordinates (x, y)": coordinates_x_y
        }

        collection13.insert_one(document)


def cumulative_wip_plot_data():
    data_order_released = list(collection9.find())
    data_order_released.sort(key=lambda x: x['Released Order Time']['Time'])

    data_production_finished = list(collection11.find())
    data_production_finished.sort(key=lambda x: x['End Expedition Time']['Time'])

    plot_data_order_released = pd.DataFrame({
        'Time': [pd.to_datetime(entry['Released Order Time']['Date'] + ' ' + entry['Released Order Time']['Time'])
                 for entry in data_order_released],
        'Cumulative Orders': [entry['Total Orders'] for entry in data_order_released]
    })
    plot_data_order_released['Cumulative Orders'] = plot_data_order_released['Cumulative Orders'].cumsum()

    plot_data_production_finished = pd.DataFrame({
        'Time': [pd.to_datetime(entry['End Expedition Time']['Date'] + ' ' + entry['End Expedition Time']['Time'])
                 for entry in data_production_finished],
        'Cumulative Orders': [entry['Total Orders'] for entry in data_production_finished]
    })
    plot_data_production_finished['Cumulative Orders'] = plot_data_production_finished['Cumulative Orders'].cumsum()

    return plot_data_order_released, plot_data_production_finished


def calculate_time_difference_wip(df, starting_point):
    if not df.empty:
        df['TimeInMinutes'] = (df['Time'] - starting_point).dt.total_seconds() / 60
        return df[['Cumulative Orders', 'TimeInMinutes']]


def create_trace_wip(df, name, color):
    if df is not None and not df.empty:
        return go.Scatter(
            x=df['TimeInMinutes'],
            y=df['Cumulative Orders'],
            mode='lines+markers',
            name=name,
            line=dict(color=color, width=2, dash='solid'),
            marker=dict(color=color, size=5),
            hoverinfo='text',
            line_shape='hv',
            hovertext=[f'Time (min): {time} <br>Cumulative orders: {orders}'
                       for time, orders in zip(df['TimeInMinutes'], df['Cumulative Orders'])])

    else:
        return go.Scatter(
            x=[],
            y=[],
            mode='lines+markers',
            name=name,
            line=dict(color=color, width=2, dash='solid'),
            marker=dict(color=color, size=5),
            hoverinfo='text')


# Functions with the plots
def plot_generated_orders(width_plot):
    data = list(collection8.find({}, {'Generated Cust_Order': 1}).sort('Generated Cust_Order.Time'))

    df = pd.DataFrame(data)

    plotly_df = pd.DataFrame({'Time': [], 'Numbers': []})

    if df.empty:
        df = {'Quantity': [], 'Time (min)': []}

    if data:
        df['Generated Cust_Order'] = pd.to_datetime(
            df['Generated Cust_Order'].apply(lambda x: f"{x['Date']} {x['Time']}"))

        interval = '10S'

        time_intervals = pd.date_range(start=df['Generated Cust_Order'].min(), end=df['Generated Cust_Order'].max(),
                                       freq=interval)

        orders_count = [df[(df['Generated Cust_Order'] >= start) & (
                df['Generated Cust_Order'] < start + pd.to_timedelta(interval))].shape[0] for start in time_intervals]

        cumulative_orders = list(pd.Series(orders_count).cumsum())

        x_labels = [(t - time_intervals[0]).seconds / 60 for t in time_intervals]

        plotly_df = pd.DataFrame({'Time': x_labels, 'Numbers': cumulative_orders})

        first_entry = collection8.find_one({},
                                           sort=[('Generated Cust_Order.Date', 1), ('Generated Cust_Order.Time', 1)])
        last_entry = collection8.find_one({},
                                          sort=[('Generated Cust_Order.Date', -1), ('Generated Cust_Order.Time', -1)])

        first_date = first_entry['Generated Cust_Order']['Date']
        first_time = first_entry['Generated Cust_Order']['Time']

        last_date = last_entry['Generated Cust_Order']['Date']
        last_time = last_entry['Generated Cust_Order']['Time']

    fig = px.line(plotly_df, x='Time', y='Numbers', labels={'Time': 'Time (sec)'},
                  line_shape='hv',
                  color_discrete_sequence=['rgb(49, 90, 146)'])

    fig.update_traces(hovertemplate=(f'<b><span style="color:rgb(49, 90, 146);">Orders generated: </span></b>'
                                     f'<span style="color:black;">%{{y}}</span><br>'
                                     f'<b><span style="color:rgb(49, 90, 146);">Time (min):</span></b> '
                                     f'<span style="color:black;">%{{x:.2f}}</span><br>'), name='')

    fig.update_layout(
        xaxis=dict(tickfont=dict(color='black'), title=dict(text='Time (min)', font_color='black'),
                   showline=False, showgrid=False, showticklabels=True),
        yaxis=dict(tickfont=dict(color='black'), title=dict(text='Quantity', font_color='black'),
                   showline=False, showgrid=True, showticklabels=True),
        title=dict(text='Order generation status', x=0.5, xanchor='center', yanchor='top'),
        showlegend=False,
        width=width_plot,
        dragmode=False)

    st.plotly_chart(fig, use_container_width=True)


def wip_plot(width_plot):
    plot_data_order_released, plot_data_production_finished = cumulative_wip_plot_data()

    if plot_data_order_released.empty or plot_data_production_finished.empty:
        plot_data_order_released = pd.DataFrame({'Time': [], 'Cumulative Orders': []})
        plot_data_production_finished = pd.DataFrame({'Time': [], 'Cumulative Orders': []})

    starting_point = min(plot_data_order_released['Time'].min(), plot_data_production_finished['Time'].min())

    new_plot_data_order_released = calculate_time_difference_wip(plot_data_order_released, starting_point)
    new_plot_data_production_finished = calculate_time_difference_wip(plot_data_production_finished, starting_point)

    colors = ['rgb(166, 58, 80)', 'rgb(21, 96, 100)']

    trace1 = create_trace_wip(new_plot_data_order_released, 'Input orders', colors[0])
    trace2 = create_trace_wip(new_plot_data_production_finished, 'Output orders', colors[1])

    trace1.update(hovertemplate=(f'<b><span style="color:{colors[0]};">Order type: </span></b>'
                                 f'<span style="color:black;">Input orders</span><br>'
                                 f'<b><span style="color:{colors[0]};">Cumulative orders:</span></b> '
                                 f'<span style="color:black;">%{{y}}</span><br>'
                                 f'<b><span style="color:{colors[0]};">Time (min):</span></b> '
                                 f'<span style="color:black;">%{{x:.2f}}</span><br>'), name='')

    trace2.update(hovertemplate=(f'<b><span style="color:{colors[1]};">Order type: </span></b>'
                                 f'<span style="color:black;">Output orders</span><br>'
                                 f'<b><span style="color:{colors[1]};">Cumulative orders:</span></b> '
                                 f'<span style="color:black;">%{{y}}</span><br>'
                                 f'<b><span style="color:{colors[1]};">Time (min):</span></b> '
                                 f'<span style="color:black;">%{{x:.2f}}</span><br>'), name='')

    fig = go.Figure(data=[trace1, trace2])

    fig.update_layout(
        xaxis=dict(
            tickfont=dict(color='black'), title=dict(text='Time (min)', font_color='black'),
            showline=False, showgrid=False, showticklabels=True),
        yaxis=dict(
            tickfont=dict(color='black'), title=dict(text='Cumulative orders', font_color='black'),
            showline=False, showgrid=True, showticklabels=True),
        title=dict(text='Cumulative order progress', x=0.5, xanchor='center'),
        width=width_plot,
        showlegend=False,
        dragmode=False)

    st.plotly_chart(fig, use_container_width=True)


def quality_distribution_plot(width_plot):
    count_approved = db[collection4].count_documents({})
    count_disapproved = db[collection5].count_documents({})

    df = {'Quantity': [count_approved, count_disapproved],
          'Quality': ['Approved', 'Disapproved']}

    fig = go.Figure()

    bar_colors = ['rgb(21, 96, 100)', 'rgb(219, 173, 106)']

    for i in range(2):
        fig.add_trace(go.Bar(
            y=[df['Quantity'][i]], x=[df['Quality'][i]],
            orientation='v', marker=dict(color=bar_colors[i]), name='',
            hovertemplate=(f'<b><span style="color:{bar_colors[i]};">Quality status: </span></b>'
                           f'<span style="color:black;">%{{x}}</span><br>'
                           f'<b><span style="color:{bar_colors[i]};">Quantity:</span></b> '
                           f'<span style="color:black;">%{{y}}</span><br>')))

    fig.update_layout(
        width=width_plot,
        title=dict(text='Quality distribution', x=0.5, xanchor='center'),
        xaxis=dict(
            tickfont=dict(color='black'), title=dict(text='Quality status', font_color='black'),
            showline=False,
            showgrid=False,
            showticklabels=True),
        yaxis=dict(
            tickfont=dict(color='black'), title=dict(text='Quantity', font_color='black'),
            showline=False,
            showgrid=True,
            showticklabels=True),
        showlegend=False)

    st.plotly_chart(fig, use_container_width=True)


def leadtime_plot(width_plot):
    collection12.drop()

    result = data_leadtime()
    lead_time_data = [doc["Lead Time (min)"] for doc in collection12.find()]

    df = pd.DataFrame(result)

    if result:
        df = pd.DataFrame(result)
        # Calculate average lead time before formatting
        average_lead_time = df['Lead Time (min)'].mean()
        
        # Display average lead time as a metric
        col1, col2, col3 = st.columns(3)
        with col2:
            st.metric("Average Lead Time", f"{average_lead_time:.2f} min")
        
        st.write("")  # Add spacing
    else:
        df = pd.DataFrame({'Order Line': [], 'Lead Time (min)': []})

    if not df.empty:
        df['Lead Time (min)'] = df['Lead Time (min)'].map(lambda x: f"{x:.2f}")
        df['Order Line'] = pd.Categorical(df['Order Line'], ordered=True)

    fig = px.bar(df, x='Order Line', y='Lead Time (min)', orientation='v',
                 title='Orders lead time analysis',
                 labels={'Lead Time (min)': 'Lead time (min)', 'Order Line': 'Order number'})

    # Customize the layout
    fig.update_traces(marker_color='rgb(49, 90, 146)', marker_line_color='rgb(49, 90, 146)',
                      marker_line_width=1.5, opacity=1,
                      hovertemplate='<b><span style="color:rgb(49, 90, 146);">Order number:</span></b> '
                                    '<span style="color:black;">%{x}</span><br>'
                                    '<b><span style="color:rgb(49, 90, 146);">Lead time:</span></b> '
                                    '<span style="color:black;">%{y} min</span><br>')

    fig.update_layout(
        width=width_plot,
        title=dict(
            text='Orders lead time analysis',
            x=0.5,
            xanchor='center'),
        xaxis=dict(
            tickfont=dict(color='black'), title=dict(text='Order number', font_color='black'),
            showline=False,
            showgrid=False,
            showticklabels=True,
            type='category'),
        yaxis=dict(
            tickfont=dict(color='black'), title=dict(text='Lead time (min)', font_color='black'),
            showline=False,
            showgrid=True,
            showticklabels=True),
        showlegend=True,
        dragmode=False)

    st.plotly_chart(fig, use_container_width=True)


def orders_distribution_plot(width_plot):
    production_orders = collection.count_documents({})
    logistics_orders = collection20.count_documents({})
    quality_orders = collection3.count_documents({})
    expedition_orders = collection6.count_documents({})

    df = {'Workstation': ['Production', 'Logistics', 'Quality', 'Expedition'],
          'Quantity': [production_orders, logistics_orders, quality_orders, expedition_orders]}

    bar_colors = ['rgb(166, 58, 80)', 'rgb(49, 90, 146)', 'rgb(219, 173, 106)', 'rgb(21, 96, 100)']

    # Serial assembly WS1 -> WS2 in every round; Round 1 also shows the boxes waiting for logistics.
    from AssemblyFlowFunctions import station_counts
    flow_counts = station_counts()
    if get_selected_game_phase() == 'Round 1':
        df = {'Workstation': ['Production', 'Logistics', 'WS1.1', 'WS1.2', 'Boxes to collect', 'WS2', 'Quality',
                              'Expedition'],
              'Quantity': [production_orders, logistics_orders, flow_counts['WS1.1'], flow_counts['WS1.2'],
                           flow_counts['Transport'], flow_counts['WS2'], quality_orders, expedition_orders]}
        bar_colors = ['rgb(166, 58, 80)', 'rgb(49, 90, 146)', 'rgb(120, 94, 160)', 'rgb(31, 122, 77)',
                      'rgb(150, 150, 150)', 'rgb(80, 140, 170)', 'rgb(219, 173, 106)', 'rgb(21, 96, 100)']
    else:
        df = {'Workstation': ['Production', 'Logistics', 'WS1.1', 'WS1.2', 'WS2', 'Quality', 'Expedition'],
              'Quantity': [production_orders, logistics_orders, flow_counts['WS1.1'], flow_counts['WS1.2'],
                           flow_counts['WS2'], quality_orders, expedition_orders]}
        bar_colors = ['rgb(166, 58, 80)', 'rgb(49, 90, 146)', 'rgb(120, 94, 160)', 'rgb(31, 122, 77)',
                      'rgb(80, 140, 170)', 'rgb(219, 173, 106)', 'rgb(21, 96, 100)']
    fig = px.bar(df, x='Workstation', y='Quantity', orientation='v',
                 title='Workstations order distribution', color='Workstation',
                 color_discrete_sequence=bar_colors)

    for i, color in enumerate(bar_colors):
        fig.data[i].update(hovertemplate=(f'<b><span style="color:{color};">Workstation:</span></b> '
                                          f'<span style="color:black;">%{{x}}</span><br>'
                                          f'<b><span style="color:{color};">Quantity:</span></b> '
                                          f'<span style="color:black;">%{{y}}</span><br>'), name='')

    fig.update_layout(
        width=width_plot,
        title=dict(text='Workstations order distribution', x=0.5, xanchor='center'),
        xaxis=dict(tickfont=dict(color='black'), title=dict(text='Workstation', font_color='black'),
                   showline=False, showgrid=False, showticklabels=True),
        yaxis=dict(tickfont=dict(color='black'), title=dict(text='Quantity', font_color='black'),
                   showline=False, showgrid=True, showticklabels=True),
        showlegend=False,
        dragmode=False)

    st.plotly_chart(fig, use_container_width=True)


def calculate_delay_orders():
    delivery_times = list(collection7.find({}, {'_id': 0, 'Order Line': 1, 'Delivery date': 1}))
    expedition_times = list(collection11.find({}, {'_id': 0, 'Order Line': 1, 'End Expedition Time': 1}))
    quantity_by_order_line = {
        str(order.get('Order Line')): order.get('Quantity', 1)
        for order in collection7.find({}, {'_id': 0, 'Order Line': 1, 'Quantity': 1})
        if order.get('Order Line') is not None
    }

    # Round 1 counts cylinders like Round 2 ("Game 1").
    is_game1 = get_selected_game_phase() in ('Game 1', 'Round 1')

    total_delay_orders = 0
    without_delay = 0

    delivery_by_order_line = {}
    for delivery_time in delivery_times:
        order_line = delivery_time.get('Order Line')
        due_date = delivery_time.get('Delivery date')
        if order_line and due_date:
            delivery_by_order_line[str(order_line)] = due_date

    # Keep one expedition time per order line to avoid counting duplicates.
    expedition_by_order_line = {}
    for expedition_time in expedition_times:
        order_line = str(expedition_time.get('Order Line', ''))
        end_time_raw = expedition_time.get('End Expedition Time', {}).get('Time')
        if not order_line or not end_time_raw:
            continue

        try:
            end_time = datetime.strptime(end_time_raw, '%H:%M:%S').time()
        except ValueError:
            try:
                end_time = datetime.strptime(end_time_raw, '%H:%M').time()
            except ValueError:
                continue

        previous_time = expedition_by_order_line.get(order_line)
        if previous_time is None or end_time > previous_time:
            expedition_by_order_line[order_line] = end_time

    for order_line, end_time in expedition_by_order_line.items():
        due_date = delivery_by_order_line.get(order_line)
        if not due_date:
            continue

        due_time_raw = due_date.replace(' h', '').strip()
        try:
            due_time = datetime.strptime(due_time_raw, '%H:%M').time()
        except ValueError:
            continue

        end_seconds = end_time.hour * 3600 + end_time.minute * 60 + end_time.second
        due_seconds = due_time.hour * 3600 + due_time.minute * 60
        order_quantity = quantity_by_order_line.get(order_line, 1)

        try:
            order_quantity = int(order_quantity)
        except (TypeError, ValueError):
            order_quantity = 1

        # Count cylinders in Game 1, otherwise keep the order-line count.
        if end_seconds > due_seconds:
            total_delay_orders += order_quantity if is_game1 else 1
        else:
            without_delay += order_quantity if is_game1 else 1

    collection25.update_one({}, {'$set': {'Total delayed orders': total_delay_orders}}, upsert=True)
    return total_delay_orders, without_delay


def plot_delay_orders(width_plot):
    total_delay_orders, without_delay = calculate_delay_orders()

    data = {'Status': ['Orders on time', 'Delayed orders'],
            'Count': [without_delay, total_delay_orders]}
    df = pd.DataFrame(data)

    color_map = {'Orders on time': 'rgb(21, 96, 100)', 'Delayed orders': 'rgb(219, 173, 106)'}

    fig = go.Figure()

    for i in range(2):
        fig.add_trace(go.Bar(
            x=[df['Status'][i]],
            y=[df['Count'][i]],
            orientation='v',
            marker=dict(color=color_map[df['Status'][i]]),
            name='',
            hovertemplate=(
                f'<b><span style="color:{color_map[df["Status"][i]]};">Order status: </span></b>'
                f'<span style="color:black;">%{{x}}</span><br>'
                f'<b><span style="color:{color_map[df["Status"][i]]};">Quantity:</span></b> '
                f'<span style="color:black;">%{{y}}</span><br>'
            )
        ))

    fig.update_layout(
        width=width_plot,
        title=dict(text='Order delivery status', x=0.5, xanchor='center'),
        xaxis=dict(
            tickfont=dict(color='black'), title=dict(text='Order status', font_color='black'),
            showline=False, showgrid=False, showticklabels=True),
        yaxis=dict(
            tickfont=dict(color='black'), title=dict(text='Quantity', font_color='black'),
            showline=False, showgrid=True, showticklabels=True),
        showlegend=False,
        dragmode=False)

    st.plotly_chart(fig, use_container_width=True)

    return total_delay_orders, without_delay



