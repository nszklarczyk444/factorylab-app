from QualityControlFunctions import *
from ExpeditionFunctions import *
from SupervisorFunctions import *
import streamlit as st


def quality_expedition_page():
    """Combined Quality Control and Expedition page for Game 2"""
    
    # Create tabs for Quality Control and Expedition
    tab1, tab2 = st.tabs(["Quality Control", "Expedition"])
    
    with tab1:
        st.title(":grey[Quality Control]", help='''In order to conduct the quality control process, check all products 
        specifications to see if it is in accordance with the requirements.''')
        st.caption("")
        quality_checks()
    
    with tab2:
        st.title(':grey[Expedition]', help='''In this final stage, kindly double-check your order details for accuracy. If 
                        everything is correct, simply click **Dispatched** to authorize shipment.''')
        st.caption("")
        display_tables_expedition()
        total_delay_orders, without_delay = calculate_delay_orders()
