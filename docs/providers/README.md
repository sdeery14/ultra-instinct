# Commercial experimentation

Sanitised, version-controlled records of running the same briefing goal on commercial always-on agents, alongside the custom build. This is the parallel track in [RFC v0.2](../rfc/Ultra-Instinct-RFC-v0.2.md), section 8.

The purpose is to learn what these products do well, what they cannot reach, and what that means for Ultra Instinct's requirements. It informs build-or-buy decisions for each capability. It is not a product ranking, and better commercial results do not by themselves end the project (owner decision D7).

## What is here

| File | Purpose |
|---|---|
| [`briefing-specification.md`](briefing-specification.md) | The provider-neutral briefing instructions given to every product |
| [`openai-dots/setup.md`](openai-dots/setup.md) | Setup steps, permissions, limitations and the configuration log for an OpenAI dot |
| [`claude-duet/setup.md`](claude-duet/setup.md) | The same for Claude Duet |
| [`evaluation.md`](evaluation.md) | How observations are made and recorded |
| [`findings-log.md`](findings-log.md) | Dated, sanitised observations |

## What never goes in this repository

- The personalised version of the briefing instructions: real interests, places, names, employers, goals.
- Account details, connector identities, calendar names or entries.
- Raw briefing outputs from any product. Summarise the observation instead.
- Screenshots that show any of the above.

Keep those in a private location of the owner's choosing. A finding is recorded here as what happened and why it matters, with no personal content.

## Permissions

Initial access for both products (owner decision D5):

- Google Calendar, read.
- Non-sensitive preferences, as written into the briefing instructions.

Nothing else is connected. No email, files, documents, purchase data, health data or journal. That includes connections the account had before the experiment: they are disconnected first. Widening access, or keeping an existing connection, is a deliberate owner decision made beforehand and recorded in the product's configuration log with its date and reason.

Two facts to keep in mind before connecting anything, from the vendors' own documentation:

- In both products, disconnecting an app does not remove what the agent has already read and remembered. Removing that needs a memory reset.
- Both vendors state that connected content can carry prompt injection.

## Who does this

The owner configures the products. No coding agent configures, messages or grants access to a commercial agent.
