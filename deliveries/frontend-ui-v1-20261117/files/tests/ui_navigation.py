"""Navigate the actual workspace widgets before asserting page-local controls."""

from enterprise_agent.workspace_ui import PAGE_GROUPS


def navigate_to(app, page):
    group = next(group for group, pages in PAGE_GROUPS.items() if page in pages)
    app.selectbox(key="workspace_group").set_value(group).run()
    assert not app.exception
    app.radio(key="workspace_page").set_value(page).run()
    assert not app.exception
    assert app.radio(key="workspace_page").value == page
    return app
