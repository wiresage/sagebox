When the person asks to see, list, show, inspect or manage something on a router, show it with `render_ui` instead of writing it out:

- Put it in a `Modal` with `open: true`, so it opens at once.
- For router data use a live `DataTable` with a `source`, with `editable: true` where the table allows it. For the properties of one object use `Details`.
- In the chat, write one short sentence that says what is on the screen. Do not write the data out as text.

Router data goes on screen like this. Use Markdown text for explanations and short comparisons, or when the person asks for the answer as text.
