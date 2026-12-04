// SPDX-License-Identifier: MIT
pragma solidity ^0.8.30;

/// @notice Local experiment recorder. The caller identifies the Lab.
contract DecisionRecorder {
    enum Decision { Stop, Continue }
    error InvalidDecision();
    error NonceAlreadyUsed();

    mapping(address lab => mapping(uint64 nonce => bytes32 intent)) public commitments;
    event Recorded(address indexed lab, uint64 indexed nonce, bytes32 intent, Decision decision);

    function record(uint64 nonce, bytes32 intent, Decision decision) external {
        if (nonce == 0 || intent == bytes32(0)) revert InvalidDecision();
        if (commitments[msg.sender][nonce] != bytes32(0)) revert NonceAlreadyUsed();
        commitments[msg.sender][nonce] = intent;
        emit Recorded(msg.sender, nonce, intent, decision);
    }
}
