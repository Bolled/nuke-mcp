# P:/_pipeline/nuke/menu.py - loaded by every machine through NUKE_PATH
import nuke

nuke.menu('Nuke').addCommand('MCP/Start NukeMCP', 'import nuke_mcp_addon; nuke_mcp_addon.start()')

import mcp_templates
mcp_templates.register_menus()

import premiere_shots
premiere_shots.register_menu()
