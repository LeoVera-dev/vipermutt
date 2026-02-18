from textual.app import App, ComposeResult 
from textual.containers import Grid
from textual.widgets import Header, Footer, Static, Input, Button
from textual import on

class ViperMuttApp(App):
    CSS = """
    Grid {
        grid-size: 1 5;
        height: 100%;
    }
    #header { grid-row: 1; grid-column: 1; }
    #status { 
        grid-row: 2; grid-column: 1;
        background: darkgreen 1;
        color: white;
        height: 3;
    }
    #sidebar { 
        grid-row: 3; 
        grid-column: 1;
        background: darkblue 1;
        color: white;
        width: 30;
    }
    #main { 
        grid-row: 3 4; 
        grid-column: 2;
        background: black;
        color: white;
    }
    #command { 
        grid-row: 5; 
        grid-column: 1 2;
        height: 3;
        border: round blue;
    }
    """

    def __init__(self):
        super().__init__()
        self.status = "Not connected"
        self.selected = "Inbox"

    def compose(self) -> ComposeResult:
        yield Header(id="header", show_clock=True)
        yield Static(id="status")
        yield Static(id="sidebar")
        yield Static(id="main")
        yield Input(id="command", placeholder=":command")
        yield Footer()

    def on_mount(self):
        self.update_status()
        self.update_sidebar()
        self.query_one("#main", Static).update("Welcome to ViperMutt\nPress :help")

    def update_status(self):
        self.query_one("#status", Static).update(f" {self.status} │ {self.selected} ")

    def update_sidebar(self):
        sidebar = self.query_one("#sidebar", Static)
        sidebar.update("📧 Inbox (23)\n📤 Sent (5)\n🗑️ Trash (1)\n⭐ Starred (0)")

    @on(Input.Submitted, "#command")
    def handle_command(self, event: Input.Submitted):
        cmd = event.input.value.strip()
        input_widget = self.query_one("#command", Input)
        
        if cmd == ":help":
            self.query_one("#main", Static).update("Commands: :login, :send, :quit, :help")
        elif cmd == ":login":
            self.status = "user@server Connected"
            self.update_status()
        elif cmd == ":quit":
            self.exit()
        elif cmd.startswith(":send"):
            self.query_one("#main", Static).update("Message sent!")
        else:
            self.query_one("#main", Static).update(f"Unknown: {cmd}")
        
        input_widget.value = ""
        input_widget.focus()

if __name__ == "__main__":
    app = ViperMuttApp()
    app.run()

