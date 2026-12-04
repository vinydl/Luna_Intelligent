import json
import httpx

url = 'http://127.0.0.1:8000/live-monitor/stream?instrument_keys=NSE_EQ%7CINE570L01029&profile=INTRADAY'
decision_data = None
current_event = None
try:
    with httpx.Client(timeout=httpx.Timeout(connect=10, read=60, write=10, pool=10)) as client:
        with client.stream('GET', url, headers={'Accept': 'text/event-stream'}) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if line.startswith('event:'):
                    current_event = line[6:].strip()
                elif line.startswith('data:') and current_event == 'decision':
                    decision_data = line[5:].lstrip()
                    break
                elif line == '':
                    current_event = None
except Exception as exc:
    print(f'ERROR: {type(exc).__name__}: {exc}')

if decision_data is None:
    print('No decision event received within 60 seconds.')
else:
    print('RAW data: line (truncated to 4000 characters):')
    print(decision_data[:4000])
    try:
        payload = json.loads(decision_data)
        def find(obj, names):
            if isinstance(obj, dict):
                for name in names:
                    if name in obj:
                        return obj[name]
                for value in obj.values():
                    result = find(value, names)
                    if result is not None:
                        return result
            elif isinstance(obj, list):
                for value in obj:
                    result = find(value, names)
                    if result is not None:
                        return result
            return None
        print('\nSUMMARY:')
        fields = [
            ('live_data_status', ['live_data_status']),
            ('opportunity presence', ['opportunity', 'opportunities']),
            ('live_session_bars', ['live_session_bars']),
            ('vwap', ['vwap']),
            ('ORB', ['orb', 'ORB']),
            ('live_rvol', ['live_rvol']),
            ('readiness', ['readiness']),
            ('chart length', ['chart_length', 'chartLength']),
            ('live_data_health', ['live_data_health']),
        ]
        for label, names in fields:
            value = find(payload, names)
            if isinstance(value, (dict, list)):
                value = json.dumps(value, separators=(',', ':'))
            print(f'{label}: {value!r}')
    except Exception as exc:
        print(f'Could not parse decision data as JSON: {type(exc).__name__}: {exc}')
