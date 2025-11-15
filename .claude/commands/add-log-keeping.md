# General
You're helping to add logs for administrator and moderator actions so that we know who's done what.

## Step 1: Study existing log keeping
### Logs source of truth
Study "source/logssource.py"
### Requests as a starting point
Study existing log keeping by checking out some examples like:
* "add_player_session" request in "requests/charactersrequests.py"
* "add_arbitrary_tokens" request in "requests/charactersrequests.py"
* "subtract_arbitrary_tokens" request in "requests/charactersrequests.py"
### Notes on study phase
* Note how important identification data is being gathered and stored.
* Someone reviewing the logs should be able to gauge who did what and for whom.

## Step 2: Ask which requests should be logged
Prompt the user to tell you which requests they want logs added to.
You should be expecting to receive the name of the request that clients of this Flask backend will be using.
For example, if the user wants you to add logging to "@app.route('/change_player_status', methods=['POST'])" in "requests/charactersrequests.py" then you should expect the user to give you "change_player_status" as the name of the request that should be logged.

## Step 3: Add the logs
Add the logging according to the patterns observed in the examples.

