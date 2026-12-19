// Osmo player: runs HyperCard stacks converted by osmoconv (see docs/player-design.md).

// Entry points used by GlobalScript
import bool Osmo_Load();            // read osmo.dat / osmoimg.dat; false if missing
import String Osmo_LoadError();     // why Osmo_Load failed (empty: no osmo.dat)
import void Osmo_Start();           // open the first stack
import void Osmo_Click();           // left mouse button pressed
import void Osmo_Idle();            // every game loop while nothing blocks
import void Osmo_Tick();            // every game loop, even while blocked
import void Osmo_Log(String s);
import void Osmo_SimClick(int x, int y);   // a click seen by running scripts (testing)
import void Osmo_SimButton(bool down);     // testing: hold or release the mouse button
import void Osmo_SetGlobal(String name, String value);  // testing: set a HyperTalk global
import void Osmo_SaveState();                           // save the kept state (before quitting)
import void Osmo_Restored();                            // after a ScummVM save was loaded
import bool Osmo_Polling();                // a running script is polling the mouse right now
import void Osmo_FlushLog();
import void Osmo_GoTo(String stack_name, int card_id);   // jump to a card (testing)
import void Osmo_ShowFile(String name);                   // testing: load an image file and draw it
import void Osmo_Bookmark();                             // screenshot + location in the log
import void Osmo_Key(int ch, bool cmdkey);                // a typed key (command: Ctrl, as Mac Command)
import bool Osmo_Typing();                               // the current card takes typing
