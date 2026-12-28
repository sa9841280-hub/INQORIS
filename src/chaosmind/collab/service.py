"""Integrated collaborative platform service facade."""

from __future__ import annotations

from .artifacts import ArtifactMixin
from .auth import AuthMixin
from .base import PlatformBase
from .collab import CollabMixin
from .contributions import ContributionMixin
from .investigations import InvestigationMixin
from .investigation_model import InvestigationModelMixin
from .investigation_collab import InvestigationCollabMixin
from .knowledge import KnowledgeMixin
from .knowledge_evolution import KnowledgeEvolutionMixin
from .orgs import OrgMixin
from .projects import ProjectMixin
from .workspaces import WorkspaceMixin
from .research import ResearchMixin
from .autonomous import AutonomousMixin
from .templates import TemplateMixin
from .cross_project import CrossProjectKnowledgeMixin
from .governance import KnowledgeGovernanceMixin
from .knowledge_analytics import KnowledgeNetworkAnalyticsMixin
from .leads import LeadMixin
from .federation import FederationMixin
from .federation_platform import FederationPlatformMixin
from .workflows import WorkflowMixin
from .experiments import ExperimentMixin
from .experiment_validation import ExperimentValidationMixin
from .extensions import ExtensionMixin
from .extension_execution import ExtensionExecutionMixin
from .agent_registry import AgentRegistryMixin
from .agent_communication import AgentCommunicationMixin
from .agent_synthesis import AgentSynthesisMixin
from .agent_orchestration import AgentOrchestrationMixin


class PlatformService(
    AuthMixin,
    LeadMixin,
    OrgMixin,
    ProjectMixin,
    WorkspaceMixin,
    ArtifactMixin,
    CollabMixin,
    ContributionMixin,
    InvestigationMixin,
    InvestigationModelMixin,
    InvestigationCollabMixin,
    KnowledgeMixin,
    KnowledgeEvolutionMixin,
    ResearchMixin,
    AutonomousMixin,
    TemplateMixin,
    CrossProjectKnowledgeMixin,
    KnowledgeGovernanceMixin,
    KnowledgeNetworkAnalyticsMixin,
    FederationPlatformMixin,
    FederationMixin,
    WorkflowMixin,
    ExperimentMixin,
    ExperimentValidationMixin,
    ExtensionMixin,
    ExtensionExecutionMixin,
    AgentRegistryMixin,
    AgentCommunicationMixin,
    AgentSynthesisMixin,
    AgentOrchestrationMixin,
    PlatformBase,
):
    """One coherent service combining identity, organizations, projects,
    artifacts, collaboration, versioning and INQORIS investigations."""

    pass
