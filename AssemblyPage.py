from AssemblyFlowFunctions import station_page


def assembly_page(station_id='Assembly1'):
    # All rounds: Assembly1 works as WS1 (base) and Assembly2 as WS2 (accessories), in series.
    # The instructions follow the model of the order assigned to the station (no manual choice).
    station_page(station_id)
