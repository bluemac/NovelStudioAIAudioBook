from backend.services.cast_suggestions import suggest_cast_groups


def test_proposes_narrator_and_character_from_unique_script_text():
    script=[{'role':'narrator','text':'The keeper watched the distant mountain as the storm gathered.'},
            {'role':7,'text':'We should leave before the rain reaches the valley.'}]
    groups=[{'id':1,'segments':[{'text':'The keeper watched the distant mountain as the storm gathered.'}]},
            {'id':2,'segments':[{'text':'We should leave before the rain reaches the valley.'}]},
            {'id':3,'segments':[{'text':'Unknown speech without a matching script here.'}]}]
    assert suggest_cast_groups(groups,script)=={'1':'narrator','2':7}


def test_ambiguous_script_or_tied_group_produces_no_guess():
    shared='We should leave before the rain reaches the valley.'
    groups=[{'id':1,'segments':[{'text':shared}]}]
    assert suggest_cast_groups(groups,[{'role':'narrator','text':shared},{'role':7,'text':shared}])=={}
    script=[{'role':'narrator','text':'The keeper watched the distant mountain as the storm gathered.'},{'role':7,'text':shared}]
    groups=[{'id':1,'segments':[{'text':script[0]['text']},{'text':shared}]}]
    assert suggest_cast_groups(groups,script)=={}
