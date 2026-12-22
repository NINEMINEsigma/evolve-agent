# Dynamic Endpoints

Use the `dynamic` toolset when an external service or browser widget needs to send a callback to the current Agent. Load the toolset when necessary and follow its current schemas.

## Ownership and lifetime

`RegisterDynamicEndpoint` registers a name for the current main session and executing Agent. Separate sub-Agents and temporary Agents do not have these tools. Each registration is identified by session, Agent, and logical name: different owners can reuse a name without replacing each other.

`ListDynamicEndpoints` lists your own registrations and their current addresses. `UnregisterDynamicEndpoint` takes the returned logical `name` and removes only your registration. Do not pass another Agent's name or an encoded path segment as the endpoint name. Missing tool ownership is an error, not permission to list or remove other owners' endpoints.

Registrations persist across process restarts for existing sessions. A session continuation can change the session ID and callback URL; retrieve the new address with `ListDynamicEndpoints` and update external callers. Remove endpoints when no longer needed. Already accepted inputs are not withdrawn by unregistering an endpoint.

## Chinese names and encoded URLs

Chinese Agent and endpoint names are supported. Registration and listing return an already URL-encoded `url` and `absolute_url`; copy them directly. Do not encode the entire returned URL again, manually decode it, or rebuild it by concatenating logical names.

Pass a logical name to registration, not a pre-encoded name. The returned `name` remains the logical name after normalizing ordinary spaces to hyphens and slashes to underscores. Empty names, dot segments, control characters, backslashes, and the explicitly rejected punctuation cannot be registered. A literal percent sign in a name is encoded as data, not treated as an existing escape sequence.

## Choose an address for the caller

- In a browser widget or session page, use the relative `url` against the application's origin.
- For a service running on the Gateway machine, use an appropriate absolute address and read `absolute_url_note`.
- For a service on another machine, combine the already-encoded path with the server's actual reachable IP address or domain. HTTPS and reverse proxy deployment require that deployment's actual origin and path arrangement.

`0.0.0.0` is a listening address. When configured, returned absolute URLs use `127.0.0.1` and explicitly apply only to callers on the Gateway machine. That loopback address points to the caller's own machine when used remotely. No public address is inferred automatically.

## Request content

POST a JSON object to the returned callback URL. Use `message` for plain text, or `content` for a string or ordered multimodal blocks in the same format as chat input. A nonempty `content` takes priority over `message`; an empty array, blank string, or array containing only blank text blocks falls back to `message`.

At least one field must supply non-blank text or valid media. Omitting both fields, leaving both empty or blank, or supplying only blank text blocks without a non-blank `message` returns HTTP 422 without queue acceptance. The service's endpoint prefix does not count as request content.

Supported blocks include text, image data URLs, input audio data with its format, and video data URLs. Preserve their order. The service adds a separate `[dynamic-endpoint]` text prefix before a block array; it does not flatten media into a business JSON description.

## When the target receives input

Only the registered Agent receives its callback. While another Agent is busy, the input stays queued.

- During the target's tool chain, a tool result can carry the input as an embedded user message.
- If the target is already in the current cascade queue, its callbacks can be committed between Agents, immediately before that participant's turn and first request begin.
- Otherwise, an idle queued round selects that target. Dynamic callbacks are isolated from other response targets.

These paths share one input record and commit confirmation, so taking an input at one opportunity does not create another copy at the next. The service does not reorder the cascade or insert an extra participant merely to receive a callback. Inputs that are not ready, require a tool call, or belong to goal continuation can form ordering barriers.

## Interpret responses and failures

HTTP 202 with `queued=true` means the input was accepted, not that it has been consumed or a reply completed. Existing `delivered=true` has the same acceptance meaning. Do not retry an accepted callback merely because the Agent is still busy; this API does not provide an idempotency key or completion acknowledgement.

Invalid request content returns standard HTTP 422 with field locations. A missing registration or incorrect session/Agent/name returns structured 404. A registered target that cannot respond in the current session returns structured 409 with `dynamic_endpoint_target_unavailable`. Use the returned business error `detail.code` and `detail.message` for diagnosis.

If a target becomes unavailable after acceptance, the original input is saved and the session displays that no response was started. Another Agent is not substituted. There is no authentication added by registering an endpoint; follow the application's existing deployment and access model.

For buttons and interactive chat HTML, see ChatHtml mod. Include the script tag required by that rendering path, use the returned relative URL, and check the HTTP result rather than promising an immediate reply.
