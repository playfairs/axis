# Lore 2.1

This is the second implementation of the **Lore Module**, that was originally
desgined for **heresy**, which was inherited by **vortex**, and later got a UI improvement.

This change for the **Lore Module** improves the UI again, but also adds more features. These
new features include but are not limited to: 

### Opt-In manually.

In order to use the **Lore Module** you now are required to opt-in before users can
add your messages to lore, this is just so people don't lorebook people who don't want their
messages logged/stored. This Opt-In message will be triggered when the user runs any of the lore
commands or a user runs `add lore` on the user.

For existing users who used the **Lore Module** with **heresy** or **vortex**, your lore is
retained, and you don't have to manually opt-in, you can still choose to opt-out if you choose.

## Context

- Adding a message to lore which replies to another message shows what the replied message was,
but does not expose the user being replied to, even if the user is the same person who added the lore.
- Adding a message to lore inside a server now includes the **Message ID** of that message, these only show if the **Lore Entry** is being viewed in the same server the message is from and the message still exists. (Toggle, disabled by default).
- Adding a message to lore now includes the actual date of when the message was sent.

## Guild Commands

- Servers can now have the option to disable the lore module for their guild if they do not want users to add any messages in the guild to lore, this can further be configured so only certain channels are exempted from lore instead of the whole guild.

## Consent and Settings

- Users can opt in with `/lore opt-in` or the button shown when someone tries to
  view their lorebook or add one of their messages. Opt-in is stored in the
  database. `/lore opt-out` deletes their entries and reply context and removes
  their opt-in.
- Lore is enabled by default for each server. Administrators with Manage Server
  can use `/lore settings enable` and `/lore settings disable`.
- Channel exemptions are managed with `/lore settings channel-add`,
  `/lore settings channel-remove`, and `/lore settings channel-list`. Exempting
  a text channel also exempts its threads.
- Source message links are disabled by default. Administrators can enable or
  disable them with `/lore settings message-ids-enable` and
  `/lore settings message-ids-disable`. A link is only displayed in the source
  server while the source message still exists.