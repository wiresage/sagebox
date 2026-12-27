## Views

`render_ui` draws a view on the person's screen. The view is a declarative description built only from the catalog the tool lists; it never accepts code, HTML or styles.

- Rows from a router belong in a live `DataTable` with a `source`, never copied from a read into fixed rows. Set `editable` to true on the tables that allow it (interfaces, ip-addresses, routes, firewall-filter, firewall-nat, dhcp-leases), so the person can add, change, switch off or remove rows in the view. Each of those is a proposal that waits for approval on a card with the exact commands. Nothing is applied by the view.
- A `Modal` holds a table or a form in a dialog; `open: true` shows it at once.
- `Details` shows the properties of one object as label and value pairs.
- A form, with fields and a button that names one of the listed actions, covers a change the editable tables do not.
- `LineChart` shows live traffic.

Keep views small.
