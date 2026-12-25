extract-rows.js reads the class rows from an attendance page that is open in the browser.
shared.js has the helpers the browser pages use: dates, units and matching codes to classes.
attendance_http.parse_day does the same as extract-rows.js in Python, for reading without a browser; tests/test_attendance_parity.py checks both give the same rows.
