{
 "entity_type": "playbooks",
 "items": [
  {
   "id": "pb_dental",
   "name": "Book a dental appointment",
   "channels": [
    "voice"
   ],
   "changeset_id": "ch_52",
   "sections": [
    {
     "steps": [
      {
       "id": "ask_when",
       "type": "ask",
       "when_to_ask": "always",
       "question_phrasing": "contextual",
       "instruction": "Ask what day and time suits the caller.",
       "variable_id": "v_when",
       "max_reask_attempts": 1
      },
      {
       "id": "say_when",
       "type": "send",
       "message_type": "exact",
       "message": "Got it, {{ variable:v_when }}."
      },
      {
       "id": "ask_name",
       "type": "ask",
       "when_to_ask": "only_when_needed",
       "question_phrasing": "contextual",
       "instruction": "Ask for the patient's name.",
       "variable_id": "v_name",
       "max_reask_attempts": 1
      },
      {
       "id": "ask_type",
       "type": "ask",
       "when_to_ask": "always",
       "question_phrasing": "exact_words",
       "exact_words": "Is this for a check-up, a cleaning, or is something hurting?",
       "variable_id": "v_type",
       "accepted_values": [
        "checkup",
        "cleaning",
        "pain"
       ],
       "fallback_value": "checkup",
       "max_reask_attempts": 1
      },
      {
       "id": "ask_phone",
       "type": "ask",
       "when_to_ask": "always",
       "question_phrasing": "contextual",
       "instruction": "Ask for a phone number for the reminder text.",
       "variable_id": "v_phone",
       "max_reask_attempts": 1
      },
      {
       "id": "say_close",
       "type": "send",
       "message_type": "exact",
       "message": "A coordinator will confirm the time by text within the hour. Thanks for calling."
      }
     ]
    }
   ]
  }
 ]
}
