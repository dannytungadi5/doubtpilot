"""Budget guard: hard caps per run. Hitting a cap pauses the agent and says why; it never fails silently.

Caps: messages processed, errors seen (a circuit breaker), and metered cost (for any paid extractor).
A paused run leaves unprocessed messages untouched, so the next run picks them up.
"""

class BudgetExceeded(Exception):
    """Raised when a cap is reached. The run pauses cleanly."""

class Budget:
    def __init__(self, max_messages=500, max_errors=5, max_cost=1.0, max_llm_calls=50):
        self.max_messages, self.max_errors, self.max_cost = max_messages, max_errors, max_cost
        self.max_llm_calls, self.llm_calls = max_llm_calls, 0
        self.messages = self.errors = 0
        self.cost = 0.0

    def before_message(self):
        if self.messages >= self.max_messages:
            raise BudgetExceeded(f"message cap reached ({self.messages}/{self.max_messages} this run)")

    def message_done(self):
        self.messages += 1

    def error(self):
        self.errors += 1
        if self.errors >= self.max_errors:
            raise BudgetExceeded(f"error circuit breaker tripped ({self.errors}/{self.max_errors} errors this run)")

    def charge(self, cost):
        self.cost += cost
        if self.cost > self.max_cost:
            raise BudgetExceeded(f"cost cap reached (${self.cost:.4f} > ${self.max_cost:.2f})")

    def snapshot(self):
        return {"messages": f"{self.messages}/{self.max_messages}", "errors": f"{self.errors}/{self.max_errors}",
                "llm_calls": f"{self.llm_calls}/{self.max_llm_calls}",
                "cost": f"${self.cost:.4f}/${self.max_cost:.2f}"}
