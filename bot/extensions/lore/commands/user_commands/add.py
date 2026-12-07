from discord import app_commands

from bot.base.imports import commands, discord
from bot.extensions.lore.commands.user_commands._common import (
    database_pool,
    guild_block_reason,
    is_allowed_content,
    is_opted_in,
    is_opted_out,
    save_lore,
)
from bot.extensions.lore.commands.user_commands.lore import lore
from bot.extensions.lore.views import OptInPromptView


@lore.command(
    name="add",
    description="Add a message to its author's lorebook.",
)
@app_commands.describe(message="Reply to a message or provide its ID.")
async def add_lore(
    ctx: commands.Context,
    message: str | None = None,
) -> None:
    if ctx.author.bot:
        await ctx.send("Bots cannot add lore entries.")
        return
    if message is None and ctx.message.reference is None:
        await ctx.send("Reply to a message or provide a message ID.")
        return

    pool = database_pool(ctx.bot)
    if await is_opted_out(pool, ctx.author.id):
        await ctx.send("You have opted out of lore and cannot add entries.")
        return

    message_id = (
        ctx.message.reference.message_id if ctx.message.reference is not None else None
    )
    if message_id is None:
        if message is None or not message.isascii() or not message.isdigit():
            await ctx.send("Provide a valid message ID or reply to a message.")
            return
        message_id = int(message)

    try:
        referenced_message = await ctx.channel.fetch_message(message_id)
    except discord.NotFound:
        await ctx.send("Could not find the referenced message.")
        return
    except discord.Forbidden:
        await ctx.send("I don't have permission to read that message.")
        return

    target = referenced_message.author
    if target.id == ctx.author.id:
        await ctx.send("You cannot add lore to your own messages.")
        return
    if target.bot:
        await ctx.send("You cannot add lore to bot messages.")
        return
    block_reason = await guild_block_reason(pool, referenced_message)
    if block_reason is not None:
        await ctx.send(block_reason)
        return
    if not await is_opted_in(pool, target.id):
        await ctx.send(
            view=OptInPromptView(
                target.id,
                pool,
                f"{target.mention} needs to opt in before their messages can be added.",
            ),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return
    if not is_allowed_content(referenced_message.content):
        await ctx.send(
            "This message contains flagged content and cannot be added to lore."
        )
        return
    if not referenced_message.content:
        await ctx.send("This message has no text to add to lore.")
        return

    result = await save_lore(pool, referenced_message, referenced_message.content)
    if result.saved is None:
        await ctx.send(
            view=OptInPromptView(
                target.id,
                pool,
                f"{target.mention} needs to opt in before their messages can be added.",
            ),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return
    if not result.saved:
        await ctx.send("Lore has already been added for this message.")
        return
    response = f"Added lore for {target.mention}."
    if result.replaced_unrepresentable_characters:
        response += (
            "\nSome characters cannot be stored in this database's text "
            "encoding and were replaced with `?`."
        )
    await ctx.send(
        response,
        allowed_mentions=discord.AllowedMentions.none(),
    )


async def add_lore_from_message(
    interaction: discord.Interaction,
    message: discord.Message,
) -> None:
    author = message.author
    if author.bot:
        await interaction.response.send_message(
            "You cannot add lore to bot messages.",
            ephemeral=True,
        )
        return
    if interaction.user.id == author.id:
        await interaction.response.send_message(
            "You cannot add lore to your own messages.",
            ephemeral=True,
        )
        return

    pool = database_pool(interaction.client)
    if await is_opted_out(pool, interaction.user.id):
        await interaction.response.send_message(
            "You have opted out of lore.",
            ephemeral=True,
        )
        return
    block_reason = await guild_block_reason(pool, message)
    if block_reason is not None:
        await interaction.response.send_message(
            block_reason,
            ephemeral=True,
        )
        return
    if not await is_opted_in(pool, author.id):
        await interaction.response.send_message(
            view=OptInPromptView(
                author.id,
                pool,
                f"{author.mention} needs to opt in before their messages can be added.",
            ),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return

    content = message.content
    if message.attachments:
        attachment_names = "\n".join(
            f"[Attachment: {attachment.filename}]" for attachment in message.attachments
        )
        content = f"{content}\n{attachment_names}" if content else attachment_names
    if not content:
        await interaction.response.send_message(
            "This message has no content to add to lore.",
            ephemeral=True,
        )
        return
    if not is_allowed_content(content):
        await interaction.response.send_message(
            "This message contains flagged content and cannot be added to lore.",
            ephemeral=True,
        )
        return
    result = await save_lore(pool, message, content)
    if result.saved is None:
        await interaction.response.send_message(
            view=OptInPromptView(
                author.id,
                pool,
                f"{author.mention} needs to opt in before their messages can be added.",
            ),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return
    if not result.saved:
        await interaction.response.send_message(
            "Lore has already been added for this message.",
            ephemeral=True,
        )
        return
    response = f"Added lore for {author.mention}."
    if result.replaced_unrepresentable_characters:
        response += (
            "\nSome characters cannot be stored in this database's text "
            "encoding and were replaced with `?`."
        )
    await interaction.response.send_message(
        response,
        ephemeral=True,
        allowed_mentions=discord.AllowedMentions.none(),
    )


async def _invoke_lore_add(
    ctx: commands.Context,
    message: str | None = None,
) -> None:
    await ctx.invoke(add_lore, message=message)


@commands.group(
    name="add",
    invoke_without_command=True,
    description="Add an entry to Lore.",
)
async def add_group(ctx: commands.Context) -> None:
    await ctx.send("Use `add lore` to add a message to Lore.")


@add_group.command(
    name="lore",
    description="Add a message to its author's lorebook.",
)
async def add_group_lore(
    ctx: commands.Context,
    message: str | None = None,
) -> None:
    await _invoke_lore_add(ctx, message)


@commands.command(
    name="addlore",
    description="Add a message to its author's lorebook.",
)
async def addlore(
    ctx: commands.Context,
    message: str | None = None,
) -> None:
    await _invoke_lore_add(ctx, message)


@commands.command(
    name="al",
    description="Add a message to its author's lorebook.",
)
async def al(
    ctx: commands.Context,
    message: str | None = None,
) -> None:
    await _invoke_lore_add(ctx, message)
