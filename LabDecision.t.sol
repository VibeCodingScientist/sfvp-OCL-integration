// SPDX-License-Identifier: MIT
pragma solidity ^0.8.33;

import {Test} from "forge-std-1.12.0/src/Test.sol";
import {Vm} from "forge-std-1.12.0/src/Vm.sol";
import {ERC1967Proxy} from "@openzeppelin-contracts-5.6.0/proxy/ERC1967/ERC1967Proxy.sol";
import {OnChainLab} from "src/OnChainLab.sol";
import {LabNFT} from "src/NFT/LabNFT.sol";
import {OnChainLabFactory} from "src/factory/OnChainLabFactory.sol";
import {OclDerivationConfig} from "src/core/OclDerivationConfig.sol";
import {ERC6551Registry} from "src/core/ERC6551Registry.sol";
import {ERC7484Registry} from "src/ERC7484Registry/ERC7484Registry.sol";
import {RootValidator} from "src/modules/validator/RootValidator.sol";
import {DecisionRecorder} from "./DecisionRecorder.sol";

contract UnusedEntryPoint {}

contract LabDecisionTest is Test {
    function testOwnerRecordsDecisionThroughCanonicalLab() public {
        address owner = makeAddr("Synthetic Lab owner");
        LabNFT implementation = new LabNFT();
        LabNFT nft = LabNFT(address(new ERC1967Proxy(
            address(implementation), abi.encodeCall(LabNFT.initialize, (address(this)))
        )));
        ERC6551Registry accounts = new ERC6551Registry();
        ERC7484Registry modules = new ERC7484Registry();
        RootValidator validator = new RootValidator();
        // The factory requires code at this address. The direct owner path does not call it.
        address unusedEntryPoint = address(new UnusedEntryPoint());
        OnChainLabFactory factory = new OnChainLabFactory(
            address(accounts), address(modules), address(nft), address(this),
            unusedEntryPoint, address(validator), address(this), address(this)
        );
        OclDerivationConfig config = new OclDerivationConfig(
            address(accounts), factory.ROUTER(), address(nft), address(this)
        );
        config.setFactory(address(factory));
        nft.setDerivationConfig(address(config));
        factory.setDerivationConfig(address(config));
        nft.setMintFee(0);

        (address account, uint256 tokenId) = factory.mintAndCreateAccount(owner);
        OnChainLab lab = OnChainLab(payable(account));
        assertEq(factory.accountOfToken(tokenId), account);
        assertEq(nft.ownerOf(tokenId), owner);
        assertEq(lab.owner(), owner);

        DecisionRecorder recorder = new DecisionRecorder();
        string memory fixture = "fixture";
        vm.serializeAddress(fixture, "account", account);
        vm.serializeAddress(fixture, "owner", owner);
        vm.serializeAddress(fixture, "nft", address(nft));
        vm.serializeAddress(fixture, "factory", address(factory));
        vm.serializeBytes32(fixture, "oclId", factory.oclIdOfToken(tokenId));
        vm.serializeUint(fixture, "tokenId", tokenId);
        vm.serializeUint(fixture, "chainId", block.chainid);
        vm.writeJson(vm.serializeAddress(fixture, "recorder", address(recorder)), "binding.json");

        _record(lab, recorder, owner, 1, DecisionRecorder.Decision.Stop, "SFVP_STOP", "stop.json", "STOP");
        _record(lab, recorder, owner, 2, DecisionRecorder.Decision.Continue, "SFVP_CONTINUE", "continue.json", "CONTINUE");
    }

    function _record(
        OnChainLab lab, DecisionRecorder recorder, address owner, uint64 nonce,
        DecisionRecorder.Decision decision, string memory input, string memory output, string memory label
    ) private {
        bytes32 commitment = vm.envBytes32(input);
        vm.recordLogs();
        vm.prank(owner);
        lab.execute(address(recorder), 0, abi.encodeCall(DecisionRecorder.record, (nonce, commitment, decision)));
        Vm.Log[] memory logs = vm.getRecordedLogs();
        bytes32 topic = keccak256("Recorded(address,uint64,bytes32,uint8)");
        uint256 matched;
        for (uint256 i; i < logs.length; ++i) {
            Vm.Log memory entry = logs[i];
            if (entry.emitter != address(recorder) || entry.topics.length != 3 || entry.topics[0] != topic) {
                continue;
            }
            ++matched;
            assertEq(entry.topics[1], bytes32(uint256(uint160(address(lab)))));
            assertEq(uint256(entry.topics[2]), nonce);
            (bytes32 loggedIntent, uint8 loggedDecision) = abi.decode(entry.data, (bytes32, uint8));
            assertEq(loggedIntent, commitment);
            assertEq(loggedDecision, uint8(decision));
            vm.serializeAddress(output, "account", address(uint160(uint256(entry.topics[1]))));
            vm.serializeUint(output, "nonce", uint256(entry.topics[2]));
            vm.serializeBytes32(output, "intent", loggedIntent);
            vm.serializeString(output, "decision", label);
            vm.writeJson(vm.serializeAddress(output, "emitter", entry.emitter), output);
        }
        assertEq(matched, 1);
        assertEq(recorder.commitments(address(lab), nonce), commitment);
    }
}
