# Tester guide

INQORIS is a local-first tool for structured problem solving. It runs on your own computer. It keeps evidence, notes, and review steps together. It does not need an internet connection to run. It is an early build.

## How to start

1. Unzip the portable zip into a new folder.
2. Open the folder and run `INQORIS.exe`.
3. Windows may show an "Unknown publisher" warning because the build is unsigned.
4. Click "More info" and then "Run anyway" if you trust the file.
5. The app opens a local web page. You can also run `INQORIS.exe --no-window`.

## Three things to try

1. Create a project and add a note. Success: the project and note appear in the list.
2. Run one operation from the operations page. Success: the operation finishes and shows a result.
3. Open the pricing page. Success: it shows the Free edition and no payment request.

## Where data and logs are

- Data: `%LOCALAPPDATA%\INQORIS`
- Logs: `%LOCALAPPDATA%\INQORIS\logs`

## How to stop

Close the window or press Ctrl+C in the console.

## How to report a problem

Send the log file and a short description of what you did. Include the build version if you know it.

This is an early build. Features may change and bugs are expected.
