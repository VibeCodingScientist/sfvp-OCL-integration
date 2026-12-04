// SPDX-License-Identifier: UNLICENSED
pragma solidity 0.8.33;

import {AuthorityAwareSFVPHandoff as Ledger} from "../contracts/AuthorityAwareSFVPHandoff.sol";
import {HandoffSuite} from "./HandoffFixture.sol";

abstract contract NativeHandoff is HandoffSuite {
    bytes32 private constant PROGRAMME = keccak256("native fixture programme");
    bytes32 private constant POLICY = keccak256("fixture assessment policy");
    bytes32 private constant EVIDENCE = keccak256("synthetic source assessment evidence");
    bytes32 private constant TRUST = keccak256("synthetic detached checkpoint trust");
    bytes32 private constant ACTION = keccak256(
        "SFVPAction(bytes32 programmeId,bytes32 stageId,bytes32 actionHash,bytes32 payloadHash,bytes32 executionHash,uint256 epoch,uint256 nonce,uint256 deadline)"
    );
    bytes32 private constant IMPORT = keccak256(
        "ImportDecision(bytes32 parentDigest,bytes32 childTermsHash,bytes32 programmeId,bytes32 stageId,bytes32 sourceCheckpointDigest,bytes32 trustPolicyHash,bytes32 parentEvidenceHash,bytes32 parentPolicyHash,uint256 epoch,uint8 proofTier,uint256 expiry,uint256 nonce)"
    );
    uint256 private constant FUNDER = 901;
    uint256 private constant CONTROLLER = 902;
    uint256 private constant ASSESSOR = 903;
    uint256 private constant IMPORTER = 904;

    function wallet(uint256 key, bytes32 value) private returns (bytes memory) {
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(key, value);
        return abi.encodePacked(r, s, v);
    }

    function auth(Ledger target, string memory action, bytes memory data, bytes32 stage,
                  uint256 epoch, uint256 key, uint64 version) private returns (Ledger.Auth memory a) {
        a = Ledger.Auth(PROGRAMME, stage, keccak256(bytes(action)), sha256(data),
                        keccak256(data), epoch, 0, target.MAX(), data, "");
        bytes32 structHash = keccak256(abi.encode(ACTION, a.programmeId, a.stageId, a.actionHash,
            a.payloadHash, a.executionHash, a.epoch, a.nonce, a.deadline));
        bytes32 signed = keccak256(abi.encodePacked("\x19\x01", target.DOMAIN_SEPARATOR(), structHash));
        if (version == 0) {
            a.signature = wallet(key, signed);
        } else {
            bytes32 versioned = approvals.digest(address(target), signed, version);
            a.signature = abi.encode(version, wallet(key, accountDigest(versioned)));
        }
    }

    function one(Ledger.Auth memory a) private pure returns (Ledger.Auth[] memory list) {
        list = new Ledger.Auth[](1);
        list[0] = a;
    }

    function openLedger() private returns (Ledger target) {
        target = new Ledger(vm.addr(IMPORTER), TRUST, approvals);
        bytes memory data = abi.encode(vm.addr(CONTROLLER), POLICY, keccak256("metadata"));
        target.perform(0, data, one(auth(target, "create-programme", data, 0, 0, CONTROLLER, 0)));
        address funder = vm.addr(FUNDER);
        vm.deal(funder, FEE);
        data = abi.encode(funder, FEE);
        Ledger.Auth[] memory signatures = one(auth(target, "deposit", data, 0, 1, FUNDER, 0));
        vm.prank(funder);
        target.perform{value: FEE}(1, data, signatures);
    }

    function terms(Ledger target, bytes32 stage) private returns (Ledger.Terms memory t) {
        t.programmeId = PROGRAMME;
        t.stageId = stage;
        t.version = 1;
        t.executor = address(account);
        t.assessor = vm.addr(ASSESSOR);
        t.controller = vm.addr(CONTROLLER);
        t.fee = FEE;
        t.taskBudget = 10;
        t.protocolHash = keccak256("fixture protocol");
        t.assessmentPolicyHash = POLICY;
        t.economicsHash = keccak256("fixture economics");
        t.auditPolicyHash = keccak256("fixture audit");
        t.deadline = target.MAX();
        t.funders = new address[](1);
        t.funders[0] = vm.addr(FUNDER);
        t.feeShares = new uint256[](1);
        t.feeShares[0] = FEE;
    }

    function encodeTerms(Ledger.Terms memory t) private pure returns (bytes memory) {
        return abi.encode(t.programmeId,t.stageId,t.version,t.previousStageId,t.previousEvidenceHash,
            t.executor,t.assessor,t.controller,t.fee,t.bond,t.taskBudget,t.protocolHash,
            t.assessmentPolicyHash,t.sanctionMode,t.economicsHash,t.auditPolicyHash,t.continuationHash,
            t.deadline,t.funders,t.feeShares,t.parentDigest,t.parentPolicyHash,
            t.sourceCheckpointDigest,t.trustPolicyHash);
    }

    function approvalsFor(Ledger target, Ledger.Terms memory t, uint256 ownerKey, uint64 version)
        private returns (Ledger.Auth[] memory list)
    {
        bool successor = t.parentDigest != 0;
        bytes memory data = encodeTerms(t);
        list = new Ledger.Auth[](3);
        list[0] = auth(target, successor ? "successor-funder" : "accept-funder", data, t.stageId, 1, FUNDER, 0);
        list[1] = auth(target, successor ? "successor-executor" : "accept-executor",
                       data, t.stageId, 1, ownerKey, version);
        list[2] = auth(target, successor ? "successor-controller" : "accept-controller",
                       data, t.stageId, 1, CONTROLLER, 0);
    }

    function complete(Ledger target, bytes32 stage, uint256 ownerKey, uint64 version) private {
        uint256 beforePayment = address(account).balance;
        bytes memory data = abi.encode(EVIDENCE, keccak256("evidence metadata"));
        target.perform(6, data, one(auth(target, "submit", data, stage, 1, ownerKey, version)));
        data = abi.encode(EVIDENCE, POLICY, true, false, uint8(1),
                          keccak256("assessment"), keccak256("audit"));
        target.perform(7, data, one(auth(target, "assess", data, stage, 1, ASSESSOR, 0)));
        target.perform(8, abi.encode(PROGRAMME, stage), new Ledger.Auth[](0));
        Ledger.Stage memory settled = target.getStage(stage);
        require(settled.status == 4 && settled.settlementCount == 1 && settled.paid == FEE);
        require(settled.recipient == address(account) && address(account).balance - beforePayment == FEE);
        require(target.totalFeeReserved() == 0 && target.totalFeePaid() == FEE);
    }

    function importDecision(Ledger target, Ledger.Terms memory t)
        private returns (Ledger.ImportDecision memory d, bytes memory signature)
    {
        d = Ledger.ImportDecision(t.parentDigest, sha256(encodeTerms(t)), PROGRAMME, t.stageId,
            t.sourceCheckpointDigest, TRUST, EVIDENCE, t.parentPolicyHash, 1, 0, target.MAX(), 1);
        bytes32 structHash = keccak256(abi.encode(IMPORT, d.parentDigest,d.childTermsHash,d.programmeId,
            d.stageId,d.sourceCheckpointDigest,d.trustPolicyHash,d.parentEvidenceHash,d.parentPolicyHash,
            d.epoch,d.proofTier,d.expiry,d.nonce));
        signature = wallet(IMPORTER, keccak256(abi.encodePacked("\x19\x01", target.DOMAIN_SEPARATOR(), structHash)));
    }

    function reject(Ledger target, Ledger.Terms memory t, Ledger.Auth[] memory signatures,
                    Ledger.ImportDecision memory decision, bytes memory importer) private {
        vm.expectRevert(Ledger.ExecutorVersionRefused.selector);
        target.acceptSuccessor(encodeTerms(t), signatures, decision, importer);
        require(target.getStage(t.stageId).status == 0 && target.totalFeeReserved() == 0);
        require(!target.importedParents(t.parentDigest) && !target.importNonces(decision.nonce));
        require(target.totalFeeAvailable() == FEE);
    }

    function testNativeSourceExport() public {
        Ledger source = openLedger();
        uint64 version = provider.version();
        Ledger.Terms memory t = terms(source, SOURCE_TERMS);
        source.perform(3, encodeTerms(t), approvalsFor(source, t, KEY_A, version));
        complete(source, t.stageId, KEY_A, version);
        string memory obj = "nativeSource";
        vm.serializeAddress(obj, "executor", source.getStage(t.stageId).recipient);
        vm.serializeUint(obj, "authorityVersionAtAcceptance", version);
        vm.serializeBytes32(obj, "terms", sha256(encodeTerms(t)));
        vm.serializeBytes32(obj, "evidence", source.getStage(t.stageId).evidenceHash);
        vm.serializeBytes32(obj, "policy", source.getStage(t.stageId).terms.assessmentPolicyHash);
        vm.serializeUint(obj, "paidUnits", source.getStage(t.stageId).paid);
        vm.writeJson(vm.serializeUint(obj, "settlements", source.getStage(t.stageId).settlementCount),
                     vm.envString("SOURCE_EXPORT"));
    }

    function testNativeDestinationAfterSourceStops() public {
        string memory path = vm.envString("SOURCE_EXPORT");
        string memory source = vm.readFile(path);
        bytes32 checkpoint = sha256(bytes(source));
        require(checkpoint == vm.envBytes32("SOURCE_CHECKPOINT"));
        require(vm.parseJsonAddress(source, ".executor") == address(account));
        require(vm.parseJsonUint(source, ".settlements") == 1 && vm.parseJsonUint(source, ".paidUnits") == FEE);
        require(vm.parseJsonBytes32(source, ".evidence") == EVIDENCE);
        require(vm.parseJsonBytes32(source, ".policy") == POLICY);
        uint64 initial = provider.version();
        require(vm.parseJsonUint(source, ".authorityVersionAtAcceptance") == initial);

        Ledger destination = openLedger();
        Ledger.Terms memory t = terms(destination, FOLLOW_UP);
        t.parentDigest = checkpoint;
        t.previousEvidenceHash = vm.parseJsonBytes32(source, ".evidence");
        t.parentPolicyHash = vm.parseJsonBytes32(source, ".policy");
        t.continuationHash = t.parentPolicyHash;
        t.sourceCheckpointDigest = keccak256(abi.encode("detached checkpoint", checkpoint));
        t.trustPolicyHash = TRUST;
        (Ledger.ImportDecision memory decision, bytes memory importer) = importDecision(destination, t);
        Ledger.Auth[] memory prior = approvalsFor(destination, t, KEY_A, initial);

        transferAuthority(ownerA, ownerB);
        reject(destination, t, prior, decision, importer);
        transferAuthority(ownerB, ownerA);
        reject(destination, t, prior, decision, importer);
        transferAuthority(ownerA, ownerB);
        uint64 current = provider.version();
        require(current == initial + 3);
        Ledger.Auth[] memory currentAuth = approvalsFor(destination, t, KEY_B, current);
        bytes memory consent = currentAuth[1].signature;
        currentAuth[1].signature = "";
        reject(destination, t, currentAuth, decision, importer);
        currentAuth[1].signature = consent;
        destination.acceptSuccessor(encodeTerms(t), currentAuth, decision, importer);
        require(destination.importedParents(t.parentDigest) && destination.totalFeeReserved() == FEE);
        complete(destination, t.stageId, KEY_B, current);
        vm.expectRevert();
        destination.perform(8, abi.encode(PROGRAMME, t.stageId), new Ledger.Auth[](0));
        require(sha256(bytes(vm.readFile(path))) == checkpoint);

        string memory obj = "nativeDestination";
        vm.serializeBytes32(obj, "sourceCheckpoint", checkpoint);
        vm.serializeAddress(obj, "executor", destination.getStage(t.stageId).recipient);
        vm.serializeUint(obj, "authorityVersion", current);
        vm.serializeUint(obj, "paidUnits", destination.getStage(t.stageId).paid);
        vm.serializeUint(obj, "settlements", destination.getStage(t.stageId).settlementCount);
        vm.writeJson(vm.serializeUint(obj, "reserves", destination.totalFeeReserved()),
                     vm.envString("DESTINATION_RECEIPT"));
    }
}
