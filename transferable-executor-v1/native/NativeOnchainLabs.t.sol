// SPDX-License-Identifier: UNLICENSED
pragma solidity 0.8.33;

import {LabsImplementation} from "./OnchainLabs.t.sol";
import {NativeHandoff} from "./NativeHandoff.sol";

contract NativeOnchainLabsTest is LabsImplementation, NativeHandoff {}
