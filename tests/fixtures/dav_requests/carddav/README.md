# CardDAV device captures

Store XML request bodies captured from real CardDAV clients here.
Do **not** invent samples. Add a file only after a device (macOS Contacts,
iOS Contacts, KAddressBook, DAVx5, …) produced the request.

## Naming

`{client}-{method}-{path}.xml`

| Part | Meaning |
|---|---|
| `client` | Short client id: `macos-contacts`, `ios-contacts`, `kaddressbook`, `davx5` |
| `method` | Lowercase HTTP/DAV verb: `options`, `propfind`, `proppatch`, `mkcol`, `put`, `report`, `delete` |
| `path` | URL path with slashes as hyphens, no host, no query string |

Examples of names to use when a real capture exists:

- `macos-contacts-propfind-addressbooks-home.xml`
- `ios-contacts-report-addressbook-query.xml`
- `davx5-put-contacts-resource.xml`
- `kaddressbook-mkcol-addressbooks-office.xml`

Keep the captured body as-is (namespaces, `Depth`, `address-data` subset).
Pair each new capture with a DAV regression test that replays it.
