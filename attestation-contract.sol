// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/token/ERC721/IERC721.sol";

/**
 * @title AgentExecutionAttestation
 * @notice Stores execution attestations from autonomous financial agents.
 *         Each attestation records a deterministic pipeline execution that
 *         can be independently verified by re-running inputs through the
 *         same pipeline and comparing output hashes.
 *
 * @dev    Agents must hold a valid ERC-8004 token to submit attestations.
 *         This is a demo contract — not audited for production use.
 */
contract AgentExecutionAttestation {

    // -----------------------------------------------------------------
    // Types
    // -----------------------------------------------------------------

    struct Attestation {
        bytes32 workflowId;
        bytes32 inputHash;
        bytes32 deterministicOutputHash;
        uint256 agentId;
        address submitter;
        uint64  timestamp;
        bytes32 clientRef;
    }

    struct WorkflowInfo {
        bytes32 definitionHash;
        string  version;
        bool    registered;
    }

    // -----------------------------------------------------------------
    // State
    // -----------------------------------------------------------------

    /// @notice The ERC-8004 agent token contract (ERC-721 compatible).
    IERC721 public immutable agentToken;

    /// @notice All attestations, indexed by attestation ID.
    mapping(uint256 => Attestation) public attestations;

    /// @notice Next attestation ID.
    uint256 public nextId;

    /// @notice Registered workflows.
    mapping(bytes32 => WorkflowInfo) public workflows;

    /// @notice Count of attestations per workflow.
    mapping(bytes32 => uint256) public workflowAttestationCount;

    // -----------------------------------------------------------------
    // Events
    // -----------------------------------------------------------------

    event WorkflowRegistered(
        bytes32 indexed workflowId,
        bytes32 definitionHash,
        string  version
    );

    event ExecutionAttested(
        uint256 indexed attestationId,
        bytes32 indexed workflowId,
        bytes32 inputHash,
        bytes32 deterministicOutputHash,
        uint256 agentId,
        address submitter,
        uint64  timestamp,
        bytes32 clientRef
    );

    // -----------------------------------------------------------------
    // Errors
    // -----------------------------------------------------------------

    error NotAgentTokenHolder();
    error WorkflowNotRegistered(bytes32 workflowId);
    error WorkflowAlreadyRegistered(bytes32 workflowId);
    error AttestationNotFound(uint256 attestationId);

    // -----------------------------------------------------------------
    // Constructor
    // -----------------------------------------------------------------

    /// @param _agentToken Address of the ERC-8004 token contract.
    constructor(address _agentToken) {
        agentToken = IERC721(_agentToken);
    }

    // -----------------------------------------------------------------
    // Modifiers
    // -----------------------------------------------------------------

    /// @dev Caller must hold at least one agent token.
    modifier onlyAgentHolder() {
        if (agentToken.balanceOf(msg.sender) == 0) {
            revert NotAgentTokenHolder();
        }
        _;
    }

    // -----------------------------------------------------------------
    // Workflow registration
    // -----------------------------------------------------------------

    /**
     * @notice Register a new workflow definition.
     * @param workflowId     Unique identifier for the workflow.
     * @param definitionHash SHA-256 of the workflow code + config.
     * @param version        Human-readable version string.
     */
    function registerWorkflow(
        bytes32 workflowId,
        bytes32 definitionHash,
        string calldata version
    ) external onlyAgentHolder {
        if (workflows[workflowId].registered) {
            revert WorkflowAlreadyRegistered(workflowId);
        }

        workflows[workflowId] = WorkflowInfo({
            definitionHash: definitionHash,
            version: version,
            registered: true
        });

        emit WorkflowRegistered(workflowId, definitionHash, version);
    }

    // -----------------------------------------------------------------
    // Attestation
    // -----------------------------------------------------------------

    /**
     * @notice Record a pipeline execution attestation.
     * @param workflowId              The registered workflow that was executed.
     * @param inputHash               SHA-256 of salted canonical inputs.
     * @param deterministicOutputHash SHA-256 of salted canonical outputs.
     * @param agentId                 The ERC-8004 token ID of the executing agent.
     * @param clientRef               Pseudonymous client reference (NOT real name).
     * @return attestationId          The ID of the new attestation.
     */
    function attest(
        bytes32 workflowId,
        bytes32 inputHash,
        bytes32 deterministicOutputHash,
        uint256 agentId,
        bytes32 clientRef
    ) external onlyAgentHolder returns (uint256 attestationId) {
        if (!workflows[workflowId].registered) {
            revert WorkflowNotRegistered(workflowId);
        }

        attestationId = nextId++;
        uint64 ts = uint64(block.timestamp);

        attestations[attestationId] = Attestation({
            workflowId: workflowId,
            inputHash: inputHash,
            deterministicOutputHash: deterministicOutputHash,
            agentId: agentId,
            submitter: msg.sender,
            timestamp: ts,
            clientRef: clientRef
        });

        workflowAttestationCount[workflowId]++;

        emit ExecutionAttested(
            attestationId,
            workflowId,
            inputHash,
            deterministicOutputHash,
            agentId,
            msg.sender,
            ts,
            clientRef
        );
    }

    // -----------------------------------------------------------------
    // Verification
    // -----------------------------------------------------------------

    /**
     * @notice Verify that an attestation's output hash matches an expected value.
     * @param attestationId         The attestation to verify.
     * @param expectedOutputHash    The hash computed by re-running the pipeline.
     * @return verified             True if hashes match.
     */
    function verify(
        uint256 attestationId,
        bytes32 expectedOutputHash
    ) external view returns (bool verified) {
        if (attestationId >= nextId) {
            revert AttestationNotFound(attestationId);
        }

        return attestations[attestationId].deterministicOutputHash == expectedOutputHash;
    }

    /**
     * @notice Get full attestation details.
     * @param attestationId The attestation to retrieve.
     */
    function getAttestation(
        uint256 attestationId
    ) external view returns (Attestation memory) {
        if (attestationId >= nextId) {
            revert AttestationNotFound(attestationId);
        }
        return attestations[attestationId];
    }

    /**
     * @notice Get the total number of attestations for a workflow.
     */
    function getAttestationCount(
        bytes32 workflowId
    ) external view returns (uint256) {
        return workflowAttestationCount[workflowId];
    }
}
