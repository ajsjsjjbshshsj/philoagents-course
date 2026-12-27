const replies = [
  '我会劝他歇一歇。',
  '我觉得他还得再努力。',
  '他过得其实挺好的。',
  '为什么这么问？'
];

// The server supplies the fixed line from the same source used for memory.
// Only the player's response starts a model turn.
export function showOpening(portrait, turn, submit) {
  portrait.display(turn.user_message || '', turn.assistant_message);
  portrait.turn = { ...turn, philosopher_id: portrait.id };
  portrait.syncInscribe?.();
  portrait.change(turn.emotion);
  if (turn.kind !== 'opening') return;

  const choices = document.createElement('div');
  choices.className = 'socrates-choices';
  for (const reply of turn.replies || replies) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = reply;
    button.onclick = () => submit(reply);
    choices.append(button);
  }
  portrait.entry.prepend(choices);
}
