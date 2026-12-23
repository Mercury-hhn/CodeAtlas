import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { CodeViewer } from '../components/CodeViewer';
import { TopBar } from '../components/TopBar';
import type { AtlasNode } from '../types/atlas';
import {
  layoutDataLineage,
  layoutImpactGraph,
  layoutSwimlanes,
  layoutWithDagre,
} from '../utils/layout';
import { tokenizeLine } from '../utils/syntax';

function makeNode(partial: Partial<AtlasNode> & { id: string; name: string }): AtlasNode {
  return {
    level: 'L3_SYMBOL',
    kind: 'method',
    qualified_name: partial.name,
    parent_id: null,
    file_path: 'src/Main.java',
    language: 'java',
    start_line: 1,
    end_line: 10,
    loc: 10,
    is_test: false,
    metadata: {},
    ...partial,
  };
}

describe('CodeAtlas V0.3 Frontend Core Utilities & Components', () => {
  it('computes non-overlapping Dagre coordinates for L1/L2/L3 nodes', () => {
    const nodes = [
      { id: 'a', position: { x: 0, y: 0 }, data: {} },
      { id: 'b', position: { x: 0, y: 0 }, data: {} },
      { id: 'c', position: { x: 0, y: 0 }, data: {} },
    ];
    const edges = [
      { id: 'e1', source: 'a', target: 'b' },
      { id: 'e2', source: 'b', target: 'c' },
    ];
    const laidOut = layoutWithDagre(nodes, edges, { direction: 'LR' });
    expect(laidOut).toHaveLength(3);
    expect(laidOut[0].position.x).toBeLessThan(laidOut[1].position.x);
    expect(laidOut[1].position.x).toBeLessThan(laidOut[2].position.x);
  });

  it('aligns architectural swimlanes from Frontend -> Endpoint -> Service -> Data', () => {
    const nodes = [
      {
        id: 'fe',
        position: { x: 0, y: 0 },
        data: { atlasNode: makeNode({ id: 'fe', name: 'submitApi', language: 'vue', file_path: 'frontend/src/views/Order.vue' }) },
      },
      {
        id: 'ep',
        position: { x: 0, y: 0 },
        data: { atlasNode: makeNode({ id: 'ep', name: 'createOrder', kind: 'endpoint', file_path: 'OrderController.java' }) },
      },
      {
        id: 'svc',
        position: { x: 0, y: 0 },
        data: { atlasNode: makeNode({ id: 'svc', name: 'reserveSlot', kind: 'method', file_path: 'InventoryGuard.java' }) },
      },
      {
        id: 'tbl',
        position: { x: 0, y: 0 },
        data: { atlasNode: makeNode({ id: 'tbl', name: 't_order', kind: 'table', language: 'sql', file_path: null }) },
      },
    ];
    const { laneNodes, positionedNodes } = layoutSwimlanes(nodes, []);
    expect(laneNodes).toHaveLength(4);
    const byId = new Map(positionedNodes.map((n) => [n.id, n.position]));
    expect(byId.get('fe')!.x).toBeLessThan(byId.get('ep')!.x);
    expect(byId.get('ep')!.x).toBeLessThan(byId.get('svc')!.x);
    expect(byId.get('svc')!.x).toBeLessThan(byId.get('tbl')!.x);
  });

  it('positions Data Lineage strictly left-to-right: writer -> center table -> reader', () => {
    const nodes = [
      {
        id: 'w',
        position: { x: 0, y: 0 },
        data: { atlasNode: makeNode({ id: 'w', name: 'insertOrder', metadata: { lineage_role: 'writer' } }) },
      },
      {
        id: 'c',
        position: { x: 0, y: 0 },
        data: { atlasNode: makeNode({ id: 'c', name: 't_order', kind: 'table', metadata: { lineage_role: 'center' } }) },
      },
      {
        id: 'r',
        position: { x: 0, y: 0 },
        data: { atlasNode: makeNode({ id: 'r', name: 'countOrder', metadata: { lineage_role: 'reader' } }) },
      },
    ];
    const { laneNodes, positionedNodes } = layoutDataLineage(nodes);
    expect(laneNodes).toHaveLength(3);
    const byId = new Map(positionedNodes.map((n) => [n.id, n.position]));
    expect(byId.get('w')!.x).toBeLessThan(byId.get('c')!.x);
    expect(byId.get('c')!.x).toBeLessThan(byId.get('r')!.x);
  });

  it('places Hop 2 left of Hop 1 and Hop 1 left of Hop 0 origin in impact sandbox layout', () => {
    const nodes = [
      { id: 'n0', position: { x: 0, y: 0 }, data: { hop: 0, role: 'origin' } },
      { id: 'n1', position: { x: 0, y: 0 }, data: { hop: 1, role: 'endpoint' } },
      { id: 'n2', position: { x: 0, y: 0 }, data: { hop: 2, role: 'indirect_caller' } },
      { id: 'nt', position: { x: 0, y: 0 }, data: { hop: -1, role: 'test' } },
    ];
    const laidOut = layoutImpactGraph(nodes);
    const byId = new Map(laidOut.map((n) => [n.id, n.position]));
    expect(byId.get('n2')!.x).toBeLessThan(byId.get('n1')!.x);
    expect(byId.get('n1')!.x).toBeLessThan(byId.get('n0')!.x);
    expect(byId.get('nt')!.y).toBeGreaterThan(byId.get('n0')!.y);
  });

  it('tokenizes Java/Python/TS lines accurately without losing characters', () => {
    const line = 'public String submitOrder(String id) { return "ok"; }';
    const tokens = tokenizeLine(line, 'java');
    expect(tokens.map((t) => t.text).join('')).toBe(line);
    expect(tokens.some((t) => t.type === 'kw' && t.text === 'public')).toBe(true);
    expect(tokens.some((t) => t.type === 'str' && t.text === '"ok"')).toBe(true);
  });

  it('renders TopBar v1.0 with 5 consolidated workspaces, ⌘K palette, Watch toggle, and Offline HTML export', () => {
    const onToggleTheme = vi.fn();
    const onOpenSettings = vi.fn();
    const onOpenCommandPalette = vi.fn();
    render(
      <TopBar
        activeView="evolution"
        onChangeView={vi.fn()}
        theme="light"
        onToggleTheme={onToggleTheme}
        onOpenSettings={onOpenSettings}
        onOpenCommandPalette={onOpenCommandPalette}
        onExportHtmlReport={vi.fn()}
        exportingHtml={false}
        watchStatus={null}
        syncing={false}
        onToggleWatch={vi.fn()}
        hasActiveRepo={true}
        hasImpactTarget={false}
        engineOnline={true}
        llmConfigured={false}
        llmModel={null}
      />,
    );
    expect(screen.getByText('CodeAtlas')).toBeInTheDocument();
    expect(screen.getByText('v1.0')).toBeInTheDocument();
    expect(screen.getByText('工作区')).toBeInTheDocument();
    expect(screen.getByText('架构百科')).toBeInTheDocument();
    expect(screen.getByText('架构图谱')).toBeInTheDocument();
    expect(screen.getByText('变更与演化')).toBeInTheDocument();
    expect(screen.getByText('体检与自测')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('open-command-palette-btn'));
    expect(onOpenCommandPalette).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByTestId('open-llm-settings-btn'));
    expect(onOpenSettings).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByTestId('theme-toggle'));
    expect(onToggleTheme).toHaveBeenCalledTimes(1);
  });

  it('renders CodeViewer with exact line highlight, IDE deep links (Cursor/VS Code), Click-to-Trace & [AI] comments', () => {
    const onToggleAnnotations = vi.fn();
    const onTraceCallLink = vi.fn();
    render(
      <CodeViewer
        repoRootPath="/workspace/sample-polyglot"
        source={{
          path: 'backend-java/OrderServiceImpl.java',
          language: 'java',
          total_lines: 10,
          window: [1, 3],
          highlight: [2, 2],
          content: 'class OrderServiceImpl {\n  public void order() { reserveSlot(); }\n}',
          lines: [
            { line: 1, text: 'class OrderServiceImpl {' },
            { line: 2, text: '  public void order() { reserveSlot(); }' },
            { line: 3, text: '}' },
          ],
          has_comments: false,
          content_sha256: 'abc123',
          file_node: null,
          symbols: [],
          call_links: [
            {
              line: 2,
              token: 'reserveSlot',
              target_id: 'node-reserve',
              target_name: 'reserveSlot(String)',
              target_kind: 'method',
              target_file: 'InventoryGuard.java',
              target_start_line: 14,
              edge_kind: 'CALLS',
            },
          ],
        }}
        loading={false}
        error={null}
        annotationsEnabled={true}
        annotationsLoading={false}
        annotationData={{
          path: 'backend-java/OrderServiceImpl.java',
          source: 'ast_fallback',
          cached: true,
          annotations: [{ line: 2, text: '核心下单方法：扣减预约名额', kind: 'symbol' }],
        }}
        onToggleAnnotations={onToggleAnnotations}
        onTraceCallLink={onTraceCallLink}
      />,
    );

    expect(screen.getByText('L2–L2')).toBeInTheDocument();
    expect(screen.getByTestId('open-in-cursor-link')).toHaveAttribute(
      'href',
      'cursor://file/workspace/sample-polyglot/backend-java/OrderServiceImpl.java:2',
    );
    expect(screen.getByTestId('open-in-vscode-link')).toHaveAttribute(
      'href',
      'vscode://file/workspace/sample-polyglot/backend-java/OrderServiceImpl.java:2',
    );
    expect(screen.getByText('核心下单方法：扣减预约名额')).toBeInTheDocument();
    expect(screen.getAllByText('AI').length).toBeGreaterThanOrEqual(1);
    fireEvent.click(screen.getByTestId('code-call-link'));
    expect(onTraceCallLink).toHaveBeenCalledWith(expect.objectContaining({ target_id: 'node-reserve' }));
    fireEvent.click(screen.getByTestId('ai-annotate-toggle'));
    expect(onToggleAnnotations).toHaveBeenCalledTimes(1);
  });
});
