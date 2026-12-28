# Working in Chipiron Website

Keep HTTP routing, request validation and presentation local. Trace
`get_move` in [the Flask app](flaskapp/flask_app.py) through
`create_chipiron_player` and `player.select_move`; engine strategy belongs in Chipiron.
[Dependencies](requirements.txt) and [package metadata](pyproject.toml) pin
`chipiron==0.1.10`. Verify that version's supported boundary before changing calls;
do not silently upgrade or transplant a newer engine API.

Start with [the move test](flaskapp/test_flask_app.py), then check the affected
HTTP response and a rejected request. That direct-call test alone does not prove
route or error behavior. Preserve existing edits and report the imported engine
version and checks; follow applicable execution and publication permissions.
