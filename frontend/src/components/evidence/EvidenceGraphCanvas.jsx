import { useMemo, useState } from 'react'
import { ExternalLink, Maximize2, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react'
import { formatINR } from '../../utils/currency'

const NODE_COLORS = {
  document: { fill: '#eff6ff', stroke: '#0284c7', badge: '#0369a1', label: 'Document' },
  clinical_evidence: { fill: '#f8fafc', stroke: '#64748b', badge: '#475569', label: 'Clinical Ref' },
  test: { fill: '#ecfeff', stroke: '#0891b2', badge: '#0e7490', label: 'Lab / Test' },
  medicine: { fill: '#f0fdfa', stroke: '#0d9488', badge: '#0f766e', label: 'Medicine' },
  procedure: { fill: '#eef2ff', stroke: '#4f46e5', badge: '#4338ca', label: 'Procedure' },
  bill_item: { fill: '#ffffff', stroke: '#0b1f3a', badge: '#0b1f3a', label: 'Bill Item' },
  audit_finding: { fill: '#fff1f2', stroke: '#dc2626', badge: '#b91c1c', label: 'Audit Finding' },
}

const CLASSIFICATION_STROKE = {
  'Evidence Matched': '#0d9488',
  'Supporting Evidence Missing': '#d97706',
  'Conflicting Information': '#dc2626',
  'Needs Human Review': '#0284c7',
}

const EDGE_STYLE = {
  supports: { stroke: '#0d9488', dash: '', label: 'Supports' },
  contradicts: { stroke: '#dc2626', dash: '6 4', label: 'Contradicts' },
  partial_match: { stroke: '#d97706', dash: '3 3', label: 'Partial Match' },
  documents_entity: { stroke: '#94a3b8', dash: '', label: 'Extracts' },
  contains_reference: { stroke: '#cbd5e1', dash: '4 4', label: 'Reference' },
  flagged_in_audit: { stroke: '#dc2626', dash: '5 3', label: 'Audit Flag' },
}

const COLUMN_HEADERS = [
  { x: 110, title: 'Medical Documents' },
  { x: 350, title: 'Clinical References' },
  { x: 590, title: 'Tests / Meds / Procedures' },
  { x: 850, title: 'Hospital Bill Items' },
  { x: 1110, title: 'Audit Findings' },
]

function truncateLabel(text, maxLen = 24) {
  if (!text) return ''
  return text.length > maxLen ? `${text.slice(0, maxLen - 1)}…` : text
}

export default function EvidenceGraphCanvas({ graph, onInspectDocument }) {
  const [selectedNodeId, setSelectedNodeId] = useState(null)
  const [layerFilter, setLayerFilter] = useState('all')
  const [zoom, setZoom] = useState(1)

  const nodes = useMemo(() => graph?.nodes || [], [graph])
  const edges = useMemo(() => graph?.edges || [], [graph])

  const filteredNodes = useMemo(() => {
    if (layerFilter === 'all') return nodes
    if (layerFilter === 'entities') {
      return nodes.filter((n) => ['test', 'medicine', 'procedure', 'clinical_evidence'].includes(n.node_type))
    }
    return nodes.filter((n) => n.node_type === layerFilter)
  }, [nodes, layerFilter])

  const visibleNodeIds = useMemo(() => new Set(filteredNodes.map((n) => n.node_id)), [filteredNodes])

  const filteredEdges = useMemo(
    () => edges.filter((e) => visibleNodeIds.has(e.source_node_id) && visibleNodeIds.has(e.target_node_id)),
    [edges, visibleNodeIds]
  )

  const nodeById = useMemo(() => {
    const map = new Map()
    nodes.forEach((n) => map.set(n.node_id, n))
    return map
  }, [nodes])

  const effectiveSelectedId =
    selectedNodeId && nodeById.has(selectedNodeId) ? selectedNodeId : nodes[0]?.node_id || null

  const connectedEdgeSet = useMemo(() => {
    const set = new Set()
    if (!effectiveSelectedId) return set
    filteredEdges.forEach((e) => {
      if (e.source_node_id === effectiveSelectedId || e.target_node_id === effectiveSelectedId) {
        set.add(e.edge_id)
      }
    })
    return set
  }, [filteredEdges, effectiveSelectedId])

  const connectedNodeSet = useMemo(() => {
    const set = new Set()
    if (!effectiveSelectedId) return set
    set.add(effectiveSelectedId)
    filteredEdges.forEach((e) => {
      if (e.source_node_id === effectiveSelectedId) set.add(e.target_node_id)
      if (e.target_node_id === effectiveSelectedId) set.add(e.source_node_id)
    })
    return set
  }, [filteredEdges, effectiveSelectedId])

  const selectedNode = effectiveSelectedId ? nodeById.get(effectiveSelectedId) : null
  const selectedConnections = useMemo(() => {
    if (!effectiveSelectedId) return { incoming: [], outgoing: [] }
    return {
      incoming: edges
        .filter((e) => e.target_node_id === effectiveSelectedId)
        .map((e) => ({ edge: e, node: nodeById.get(e.source_node_id) })),
      outgoing: edges
        .filter((e) => e.source_node_id === effectiveSelectedId)
        .map((e) => ({ edge: e, node: nodeById.get(e.target_node_id) })),
    }
  }, [edges, effectiveSelectedId, nodeById])

  if (!graph || nodes.length === 0) {
    return (
      <div className="empty-state-box">
        Run Clinical Evidence Analysis to construct the NetworkX evidence graph.
      </div>
    )
  }

  const maxY = nodes.reduce((acc, n) => Math.max(acc, Number(n.pos_y || 0)), 320)
  const baseHeight = Math.max(380, maxY + 110)
  const baseWidth = 1240
  const svgWidth = Math.round(baseWidth * zoom)
  const svgHeight = Math.round(baseHeight * zoom)

  return (
    <div className="evidence-graph-shell">
      <div className="evidence-graph-toolbar">
        <div className="evidence-layer-pills" role="group" aria-label="Filter graph nodes">
          {[
            { id: 'all', label: 'All Nodes' },
            { id: 'document', label: 'Documents' },
            { id: 'entities', label: 'Clinical Entities' },
            { id: 'bill_item', label: 'Bill Items' },
            { id: 'audit_finding', label: 'Audit Findings' },
          ].map((opt) => (
            <button
              key={opt.id}
              type="button"
              className={`filter-pill-btn ${layerFilter === opt.id ? 'active' : ''}`}
              onClick={() => setLayerFilter(opt.id)}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <div className="evidence-zoom-controls">
          <button
            type="button"
            className="btn-secondary btn-sm"
            onClick={() => setZoom((z) => Math.max(0.7, Number((z - 0.15).toFixed(2))))}
            aria-label="Zoom out graph"
          >
            <ZoomOut size={14} />
          </button>
          <span className="tabular-nums zoom-pct">{Math.round(zoom * 100)}%</span>
          <button
            type="button"
            className="btn-secondary btn-sm"
            onClick={() => setZoom((z) => Math.min(1.5, Number((z + 0.15).toFixed(2))))}
            aria-label="Zoom in graph"
          >
            <ZoomIn size={14} />
          </button>
          <button
            type="button"
            className="btn-secondary btn-sm"
            onClick={() => {
              setZoom(1)
              setLayerFilter('all')
            }}
            aria-label="Reset graph view"
          >
            <RotateCcw size={14} />
          </button>
        </div>
      </div>

      <div className="evidence-legend-bar">
        {Object.entries(EDGE_STYLE).map(([key, style]) => (
          <span key={key} className="evidence-legend-item">
            <svg width="26" height="10" aria-hidden="true">
              <line
                x1="2"
                y1="5"
                x2="24"
                y2="5"
                stroke={style.stroke}
                strokeWidth="2.2"
                strokeDasharray={style.dash}
              />
            </svg>
            <span>{style.label}</span>
          </span>
        ))}
      </div>

      <div className="evidence-graph-layout">
        <div className="evidence-svg-scroll">
          <svg
            width={svgWidth}
            height={svgHeight}
            viewBox={`0 0 ${baseWidth} ${baseHeight}`}
            className="evidence-svg-canvas"
            role="img"
            aria-label="Interactive Clinical Evidence Intelligence Graph"
          >
            <defs>
              <marker id="arrow-supports" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                <path d="M0,1 L7,4 L0,7 Z" fill="#0d9488" />
              </marker>
              <marker id="arrow-contradicts" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                <path d="M0,1 L7,4 L0,7 Z" fill="#dc2626" />
              </marker>
              <marker id="arrow-partial" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                <path d="M0,1 L7,4 L0,7 Z" fill="#d97706" />
              </marker>
              <marker id="arrow-neutral" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                <path d="M0,1 L7,4 L0,7 Z" fill="#94a3b8" />
              </marker>
            </defs>

            {/* Column Headers */}
            {COLUMN_HEADERS.map((col) => (
              <g key={col.title}>
                <line
                  x1={col.x}
                  y1={36}
                  x2={col.x}
                  y2={baseHeight - 20}
                  stroke="#f1f5f9"
                  strokeWidth="1.5"
                />
                <text
                  x={col.x}
                  y={24}
                  textAnchor="middle"
                  fill="#64748b"
                  fontSize="11"
                  fontWeight="700"
                >
                  {col.title.toUpperCase()}
                </text>
              </g>
            ))}

            {/* Edges */}
            {filteredEdges.map((edge) => {
              const src = nodeById.get(edge.source_node_id)
              const dst = nodeById.get(edge.target_node_id)
              if (!src || !dst) return null

              const x1 = src.pos_x + 86
              const y1 = src.pos_y
              const x2 = dst.pos_x - 88
              const y2 = dst.pos_y
              const midX = (x1 + x2) / 2
              const style = EDGE_STYLE[edge.relationship_type] || { stroke: '#94a3b8', dash: '' }
              const isHighlighted = connectedEdgeSet.has(edge.edge_id)
              const opacity = effectiveSelectedId ? (isHighlighted ? 0.95 : 0.22) : 0.78

              const markerId =
                edge.relationship_type === 'supports'
                  ? 'url(#arrow-supports)'
                  : edge.relationship_type === 'contradicts' || edge.relationship_type === 'flagged_in_audit'
                    ? 'url(#arrow-contradicts)'
                    : edge.relationship_type === 'partial_match'
                      ? 'url(#arrow-partial)'
                      : 'url(#arrow-neutral)'

              return (
                <path
                  key={edge.edge_id}
                  d={`M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}`}
                  fill="none"
                  stroke={style.stroke}
                  strokeWidth={isHighlighted ? 2.6 : 1.7}
                  strokeDasharray={style.dash}
                  strokeOpacity={opacity}
                  markerEnd={markerId}
                />
              )
            })}

            {/* Nodes */}
            {filteredNodes.map((node) => {
              const palette = NODE_COLORS[node.node_type] || NODE_COLORS.clinical_evidence
              const billClass = node.metadata?.classification
              const borderStroke =
                node.node_type === 'bill_item' && billClass
                  ? CLASSIFICATION_STROKE[billClass] || palette.stroke
                  : palette.stroke
              const isSelected = node.node_id === effectiveSelectedId
              const isNeighbor = connectedNodeSet.has(node.node_id)
              const dimNode = effectiveSelectedId && !isNeighbor

              return (
                <g
                  key={node.node_id}
                  transform={`translate(${node.pos_x - 86}, ${node.pos_y - 26})`}
                  onClick={() => setSelectedNodeId(node.node_id)}
                  style={{ cursor: 'pointer', opacity: dimNode ? 0.42 : 1 }}
                >
                  <rect
                    width="172"
                    height="52"
                    rx="10"
                    fill={palette.fill}
                    stroke={borderStroke}
                    strokeWidth={isSelected ? 3 : 1.6}
                  />
                  <rect x="6" y="6" width="76" height="15" rx="5" fill={palette.badge} opacity="0.14" />
                  <text x="12" y="17" fontSize="9.5" fontWeight="700" fill={palette.badge}>
                    {palette.label.toUpperCase()}
                  </text>
                  {node.page_number && (
                    <text x="164" y="17" textAnchor="end" fontSize="9.5" fontWeight="600" fill="#64748b">
                      p.{node.page_number}
                    </text>
                  )}
                  <text x="10" y="37" fontSize="11.5" fontWeight="700" fill="#0b1f3a">
                    {truncateLabel(node.label, 22)}
                  </text>
                </g>
              )
            })}
          </svg>
        </div>

        {/* Selected Node Details Drawer */}
        <aside className="evidence-inspector-panel" aria-label="Selected Graph Node Inspector">
          <div className="inspector-header">
            <Maximize2 size={15} color="#0d9488" />
            <span>Node &amp; Relationship Inspector</span>
          </div>

          {selectedNode ? (
            <div className="inspector-body">
              <div className="inspector-node-title">{selectedNode.label}</div>
              <div className="inspector-meta-list">
                <div>
                  <strong>Node Type:</strong>{' '}
                  {NODE_COLORS[selectedNode.node_type]?.label || selectedNode.node_type}
                </div>
                {selectedNode.source_document_id && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                    <strong>Source Doc:</strong>
                    {onInspectDocument ? (
                      <button
                        type="button"
                        className="source-ref-btn"
                        onClick={() =>
                          onInspectDocument(
                            selectedNode.source_document_id,
                            selectedNode.page_number || 1,
                            selectedNode.node_type === 'document' ? '' : selectedNode.label
                          )
                        }
                      >
                        <span>
                          {selectedNode.source_document_id}
                          {selectedNode.page_number ? ` · p.${selectedNode.page_number}` : ''}
                        </span>
                        <ExternalLink size={12} />
                      </button>
                    ) : (
                      <code>{selectedNode.source_document_id}</code>
                    )}
                  </div>
                )}
                {selectedNode.page_number && (
                  <div>
                    <strong>Page Reference:</strong> Page {selectedNode.page_number}
                  </div>
                )}
                {selectedNode.metadata?.classification && (
                  <div>
                    <strong>Evidence Status:</strong> {selectedNode.metadata.classification}
                  </div>
                )}
                {selectedNode.metadata?.billed_total_amount !== undefined &&
                  selectedNode.metadata?.billed_total_amount !== null && (
                    <div>
                      <strong>Billed Amount:</strong>{' '}
                      {formatINR(selectedNode.metadata.billed_total_amount)}
                    </div>
                  )}
                {selectedNode.metadata?.quantity !== undefined &&
                  selectedNode.metadata?.quantity !== null && (
                    <div>
                      <strong>Extracted Quantity:</strong> {selectedNode.metadata.quantity}{' '}
                      {selectedNode.metadata?.unit || ''}
                    </div>
                  )}
                {selectedNode.metadata?.date && (
                  <div>
                    <strong>Documented Date:</strong> {selectedNode.metadata.date}
                  </div>
                )}
                {selectedNode.metadata?.conflict_markers?.length > 0 && (
                  <div className="inspector-warning">
                    <strong>Conflict Cues:</strong>{' '}
                    {selectedNode.metadata.conflict_markers.join(', ')}
                  </div>
                )}
                {selectedNode.metadata?.summary && (
                  <div className="inspector-note-box">{selectedNode.metadata.summary}</div>
                )}
              </div>

              <div className="inspector-links-section">
                <div className="inspector-links-title">
                  Connected Nodes ({selectedConnections.incoming.length + selectedConnections.outgoing.length})
                </div>
                {selectedConnections.incoming.map(({ edge, node }) => (
                  <button
                    key={edge.edge_id}
                    type="button"
                    className="inspector-link-chip"
                    onClick={() => node && setSelectedNodeId(node.node_id)}
                  >
                    ← {edge.relationship_type.replace(/_/g, ' ')}: {node?.label || edge.source_node_id}
                  </button>
                ))}
                {selectedConnections.outgoing.map(({ edge, node }) => (
                  <button
                    key={edge.edge_id}
                    type="button"
                    className="inspector-link-chip"
                    onClick={() => node && setSelectedNodeId(node.node_id)}
                  >
                    → {edge.relationship_type.replace(/_/g, ' ')}: {node?.label || edge.target_node_id}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <p className="muted-note">Click any node in the graph to inspect clinical links and sources.</p>
          )}
        </aside>
      </div>
    </div>
  )
}
