import asyncio
import uuid
from datetime import datetime, UTC
import sys
import os

# Add the packages/core/src directory to sys.path
sys.path.append(os.path.join(os.getcwd(), "packages/core/src"))

from agent_core.persistence.session_store import SessionStore
from agent_core.persistence.conversation_tree_store import ConversationTreeStore
from agent_core.services.conversation_tree_service import ConversationTreeService
from agent_core.models.session import ( SessionRecord as Session,
    ChatNodeRecord, MessageRole, MessageStatus, 
    NodeSourceKind, NodeLeafBookmarkRecord, VersionGroupSelectionRecord
)

class MockSessionStore:
    def __init__(self):
        self.sessions = {}
    async def get_session(self, session_id):
        return self.sessions.get(session_id)
    async def update_current_leaf(self, session_id, leaf_id):
        if session_id in self.sessions:
            self.sessions[session_id].current_leaf_node_id = leaf_id

class MockTreeStore:
    def __init__(self):
        self.nodes = []
        self.bookmarks = {}
        self.selections = {}
    async def list_nodes(self, session_id):
        return [n for n in self.nodes if n.session_id == session_id]
    async def get_node(self, session_id, node_id):
        for n in self.nodes:
            if n.session_id == session_id and n.id == node_id:
                return n
        return None
    async def add_versioned_node(self, node):
        self.nodes.append(node)
        return node
    async def get_max_version_index(self, session_id, group_id):
        indices = [n.version_index for n in self.nodes if n.session_id == session_id and n.version_group_id == group_id]
        return max(indices) if indices else 0
    async def upsert_version_selection(self, selection):
        self.selections[(selection.session_id, selection.version_group_id)] = selection.selected_node_id
    async def upsert_node_bookmark(self, bookmark):
        self.bookmarks[(bookmark.session_id, bookmark.node_id)] = bookmark
    async def get_node_bookmark(self, session_id, node_id):
        return self.bookmarks.get((session_id, node_id))

async def main():
    session_store = MockSessionStore()
    tree_store = MockTreeStore()
    service = ConversationTreeService(session_store, tree_store)

    session_id = str(uuid.uuid4())
    session = Session(id=session_id, current_leaf_node_id=None)
    session_store.sessions[session_id] = session

    now = datetime.now(UTC)
    
    # Root user u1
    u1 = ChatNodeRecord(
        id="u1", session_id=session_id, parent_id=None, role=MessageRole.HUMAN,
        content="u1", status=MessageStatus.COMPLETED, version_group_id="vg1", version_index=1,
        source_kind=NodeSourceKind.MESSAGE, created_at=now, updated_at=now
    )
    tree_store.nodes.append(u1)

    # Assistant a1 under u1
    a1 = ChatNodeRecord(
        id="a1", session_id=session_id, parent_id="u1", role=MessageRole.AI,
        content="a1", status=MessageStatus.COMPLETED, version_group_id="vg2", version_index=1,
        source_kind=NodeSourceKind.MESSAGE, created_at=now, updated_at=now
    )
    tree_store.nodes.append(a1)

    # Branch A ending at aa under a1
    aa = ChatNodeRecord(
        id="aa", session_id=session_id, parent_id="a1", role=MessageRole.HUMAN,
        content="aa", status=MessageStatus.COMPLETED, version_group_id="vg3", version_index=1,
        source_kind=NodeSourceKind.MESSAGE, created_at=now, updated_at=now
    )
    tree_store.nodes.append(aa)

    # Branch B ending at ab under a1 (created "later" or at least as another descendant)
    ab = ChatNodeRecord(
        id="ab", session_id=session_id, parent_id="a1", role=MessageRole.HUMAN,
        content="ab", status=MessageStatus.COMPLETED, version_group_id="vg4", version_index=1,
        source_kind=NodeSourceKind.MESSAGE, created_at=now, updated_at=now
    )
    tree_store.nodes.append(ab)

    # Set current_leaf_node_id to aa
    session.current_leaf_node_id = "aa"

    print(f"Initial leaf: {session.current_leaf_node_id}")

    # Call retry_assistant(session.id, a1.id)
    # This will create a new node a2 in vg2 and set it as current leaf
    await service.retry_assistant(session_id, "a1")
    
    a2_node = next(n for n in tree_store.nodes if n.version_group_id == "vg2" and n.id != "a1")
    print(f"After retry, current leaf: {session.current_leaf_node_id} (New node: {a2_node.id})")

    # Call select_version to switch back to a1
    await service.select_version(session_id, "vg2", "a1")
    
    print(f"Restored current leaf: {session.current_leaf_node_id}")
    
    # Build session detail to get visible path
    detail = await service.build_session_detail(session_id)
    print(f"Visible path: {detail.visible_path}")

    if session.current_leaf_node_id == "aa":
        print("Summary: It correctly restores aa.")
    elif session.current_leaf_node_id == "ab":
        print("Summary: It incorrectly jumps to the latest leaf ab.")
    else:
        print(f"Summary: It went to some other node: {session.current_leaf_node_id}")

if __name__ == "__main__":
    asyncio.run(main())
