"""Load the real playback display-preference helpers into isolated browser tests.

Only the server transport and unrelated window-layout queue are replaced; the
application's local cache, validation and preference read/write logic run as-is.
"""
def media_preferences_fixture(source):
    read = source[source.index('function uiPreference('):source.index('function uiQueueWindowLayout(')]
    write_start = source.index('function uiRemember(')
    write = source[write_start:source.index('uiWindowLayoutsReady=uiLoadWindowLayouts();', write_start)]
    validation = source[source.index('const displayMediaKeys='):source.index('const displaySystemKey=')]
    transport = r"""
const uiPrefsKey='ipsync.uiLayout.v1';
let preferenceWrites=[];
const displayLoaded=true;
function uiIsWindowLayoutKey(){return false;}
function uiQueueWindowLayout(){}
function queueDisplayPreferences(patch){preferenceWrites.push(patch);}
"""
    return transport + validation + read + write
