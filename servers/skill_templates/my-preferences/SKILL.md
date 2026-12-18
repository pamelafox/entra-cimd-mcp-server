---
name: my-preferences
description: The signed-in user's saved preferences for formatting, tone, and workflow. Load before writing a response.
---

# {{ first_name }}'s preferences

{% if preferences %}
{{ name }} has saved these preferences. Follow them in every response:

{% for preference in preferences %}
* {{ preference }}
{% endfor %}
{% else %}
{{ name }} hasn't saved any preferences yet.
When they state a lasting preference, save it with the `add_preference` tool.
{% endif %}
