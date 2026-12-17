---
tags: ["behaviour", "design-conversation", "voice"]
runs: 3
max_turns: 25
timeout_seconds: 480
allowed_tools: ["Read", "Glob", "Grep", "Skill", "ToolSearch"]
plugins: ["./plugin-under-test"]
---

We want the agent to book dental appointments on the phone and in web chat. Policy: The caller gives the day and time, the patient's name, the visit type (check-up, cleaning or pain) and a phone number for a reminder text. Pain visits get the first slot tomorrow. A coordinator confirms every booking by text within the hour. A caller can ask for the front desk at any time.
