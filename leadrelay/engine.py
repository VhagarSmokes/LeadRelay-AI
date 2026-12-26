"""Background worker for processing messages and provider integrations."""

from .providers import DeliveryRejected


class Engine:

    def __init__(self, db, providers):
        self.db = db
        self.providers = providers

    def has_crm_handoff(self, phone):
        """Check whether this contact already has a CRM handoff."""

        with self.db.tx() as con:

            row = self.db.q(
                con,
                """
                SELECT sid
                FROM messages
                WHERE phone = ?
                AND crm_status IN (
                    'pending',
                    'syncing',
                    'synced',
                    'review'
                )
                LIMIT 1
                """,
                (phone,)
            ).fetchone()

            return row is not None

    def tick(self):

        # Resume previously generated replies.

        sid = self.db.ready()

        if sid:
            self.deliver(sid)
            return True

        # Claim an incoming message.

        item = self.db.claim()

        if item:

            sid = item["sid"]

            # Respect customer opt-outs.

            if self.db.opted_out(item["phone"]):

                self.db.transition(
                    sid,
                    "suppressed",
                    "suppressed",
                    "Contact opted out before generation"
                )

                return True

            # Generate the AI response.

            try:

                history = self.db.history(
                    item["phone"],
                    item["seq"]
                )

                reply = self.providers.generate(
                    item["body"],
                    history
                )

            except Exception as exc:

                retry = item["attempts"] + 1 < 3

                self.db.transition(
                    sid,
                    "queued" if retry else "failed",
                    "ai_retry" if retry else "failed",
                    (
                        "AI generation will retry"
                        if retry
                        else "AI generation exhausted retries"
                    ),
                    error=type(exc).__name__
                )

                return True

            # Persist the generated response.

            self.db.transition(
                sid,
                "ready",
                "ai_ready",
                "Reply persisted before external SMS request",
                reply=reply.reply,
                qualified=int(reply.qualified),
                error=None
            )

            self.deliver(sid)

            return True

        # Process qualified leads awaiting CRM synchronization.

        crm = self.db.claim_crm()

        if crm:

            try:

                self.providers.sync_crm(
                    crm,
                    self.db.history(
                        crm["phone"],
                        crm["seq"]
                    )
                )

            except Exception as exc:

                self.db.crm_result(
                    crm["sid"],
                    "review",
                    f"CRM request needs review: {type(exc).__name__}"
                )

            else:

                self.db.crm_result(
                    crm["sid"],
                    "synced",
                    "CRM API acknowledged qualified lead"
                )

            return True

        return False

    def deliver(self, sid):

        # Atomically claim the outbound send.

        row = self.db.claim_send(sid)

        if not row:
            return

        try:

            provider_id = self.providers.send(
                sid,
                row["phone"],
                row["reply"]
            )

        except DeliveryRejected as exc:

            self.db.transition(
                sid,
                "failed",
                "failed",
                str(exc),
                error="SMS rejected"
            )

        except Exception as exc:

            self.db.transition(
                sid,
                "uncertain",
                "uncertain",
                (
                    f"SMS acceptance unknown "
                    f"({type(exc).__name__}); "
                    "do not automatically resend"
                ),
                error=type(exc).__name__
            )

        else:

            # Prevent redundant CRM handoffs for the same contact.

            needs_crm_sync = (
                row["qualified"]
                and not self.has_crm_handoff(row["phone"])
            )

            self.db.transition(
                sid,
                "sent",
                "sms_accepted",
                "SMS provider accepted reply",
                provider_id=provider_id,
                crm_status=(
                    "pending"
                    if needs_crm_sync
                    else "not_required"
                ),
                error=None
            )