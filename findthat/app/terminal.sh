#!/bin/bash
# Startskript für das FindThat-Terminal (läuft in ttyd)
cd "$HOME" || cd /
export PS1='\[\e[36m\]findthat\[\e[0m\]:\w\$ '
if [ ! -f "$CLAUDE_CONFIG_DIR/.credentials.json" ]; then
  printf '\n\e[1mClaude ist noch nicht angemeldet.\e[0m\n'
  printf 'Tippe \e[36mclaude\e[0m und Enter, wähle "Claude account with subscription",\n'
  printf 'öffne den Link, melde dich an und füge den Code hier wieder ein.\n'
  printf 'Danach mit /exit raus – FindThat nutzt dann dein Abo (Haiku).\n\n'
else
  printf '\n\e[32mClaude ist angemeldet.\e[0m FindThat erkennt Filme jetzt automatisch.\n'
  printf 'Mit \e[36mclaude\e[0m kannst du hier auch selbst chatten.\n\n'
fi
exec bash --norc -i
