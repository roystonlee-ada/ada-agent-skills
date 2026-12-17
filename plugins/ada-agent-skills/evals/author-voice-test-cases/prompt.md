---
tags: ["behaviour", "author-playbook", "voice"]
runs: 3
max_turns: 25
timeout_seconds: 480
allowed_tools: ["Read", "Glob", "Grep", "Skill", "ToolSearch"]
plugins: ["./plugin-under-test"]
---

DESIGN-APPROVED dental-booking, for web chat and phone. The caller gives the day and time, the patient's name, the visit type (check-up, cleaning or pain) and a phone number for a reminder text. Pain visits get the first slot tomorrow. A coordinator confirms every booking by text within the hour. A caller can ask for the front desk at any time. Scenarios: (1) books a check-up; (2) a pain visit gets the first slot tomorrow; (3) asks for the front desk. Save the test cases first.
