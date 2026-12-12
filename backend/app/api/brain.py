import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.brain import BrainLink, BrainNode
from app.schemas.brain import (
    BrainGraphResponse,
    BrainHarvestResponse,
    BrainLinkCreate,
    BrainLinkResponse,
    BrainNodeCreate,
    BrainNodeResponse,
    BrainNodeUpdate,
    BrainPositionUpdate,
)
from app.services.brain.service import BrainService

router = APIRouter(prefix="/brain", tags=["Second Brain"])


def _node_response(node: BrainNode) -> BrainNodeResponse:
    try:
        tags = json.loads(node.TagsJSON or "[]")
        if not isinstance(tags, list):
            tags = []
    except (TypeError, ValueError):
        tags = []
    return BrainNodeResponse(
        brain_node_id=node.BrainNodeID,
        title=node.Title,
        kind=node.Kind,
        status=node.Status,
        direction=node.Direction,
        timeframe=node.Timeframe,
        session=node.Session,
        rules_text=node.RulesText,
        tags=[str(t) for t in tags],
        source_type=node.SourceType,
        source_ref=node.SourceRef,
        trade_count=node.TradeCount,
        win_rate=float(node.WinRate) if node.WinRate is not None else None,
        expectancy_r=float(node.ExpectancyR) if node.ExpectancyR is not None else None,
        profit_factor=float(node.ProfitFactor) if node.ProfitFactor is not None else None,
        net_return_r=float(node.NetReturnR) if node.NetReturnR is not None else None,
        strength=float(node.Strength),
        pos_x=node.PosX,
        pos_y=node.PosY,
        notes=node.Notes,
        created_at_utc=node.CreatedAtUTC,
        updated_at_utc=node.UpdatedAtUTC,
    )


def _link_response(link: BrainLink) -> BrainLinkResponse:
    return BrainLinkResponse(
        brain_link_id=link.BrainLinkID,
        source_node_id=link.SourceNodeID,
        target_node_id=link.TargetNodeID,
        relation=link.Relation,
        weight=float(link.Weight),
        created_at_utc=link.CreatedAtUTC,
    )


@router.get("/graph", response_model=BrainGraphResponse)
def get_brain_graph(db: Session = Depends(get_db)) -> BrainGraphResponse:
    graph = BrainService(db=db).get_graph()
    return BrainGraphResponse(
        nodes=[_node_response(n) for n in graph["nodes"]],
        links=[_link_response(link) for link in graph["links"]],
        stats=graph["stats"],
    )


@router.post("/nodes", response_model=BrainNodeResponse, status_code=status.HTTP_201_CREATED)
def create_brain_node(
    request: BrainNodeCreate, db: Session = Depends(get_db)
) -> BrainNodeResponse:
    try:
        node = BrainService(db=db).create_node(request.model_dump())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return _node_response(node)


@router.put("/nodes/{node_id}", response_model=BrainNodeResponse)
def update_brain_node(
    node_id: int, request: BrainNodeUpdate, db: Session = Depends(get_db)
) -> BrainNodeResponse:
    try:
        node = BrainService(db=db).update_node(node_id, request.model_dump())
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return _node_response(node)


@router.put("/nodes/{node_id}/position", response_model=BrainNodeResponse)
def set_brain_node_position(
    node_id: int, request: BrainPositionUpdate, db: Session = Depends(get_db)
) -> BrainNodeResponse:
    try:
        node = BrainService(db=db).set_position(node_id, request.pos_x, request.pos_y)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _node_response(node)


@router.delete("/nodes/{node_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_brain_node(node_id: int, db: Session = Depends(get_db)) -> None:
    try:
        BrainService(db=db).delete_node(node_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/links", response_model=BrainLinkResponse, status_code=status.HTTP_201_CREATED)
def create_brain_link(
    request: BrainLinkCreate, db: Session = Depends(get_db)
) -> BrainLinkResponse:
    try:
        link = BrainService(db=db).create_link(
            request.source_node_id,
            request.target_node_id,
            request.relation,
            request.weight,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return _link_response(link)


@router.delete("/links/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_brain_link(link_id: int, db: Session = Depends(get_db)) -> None:
    try:
        BrainService(db=db).delete_link(link_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/harvest", response_model=BrainHarvestResponse)
def harvest_brain_wins(db: Session = Depends(get_db)) -> BrainHarvestResponse:
    result = BrainService(db=db).harvest_wins()
    return BrainHarvestResponse(**result)
